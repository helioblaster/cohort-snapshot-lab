import copy
import json
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).parent
DEMO = json.loads((ROOT / "demo.json").read_text())


def run(events=DEMO, period="2026-01-31", cutoff="2026-01-31", raw=None):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT/"snapshot.py"), "--period", period, "--as-of", cutoff],
        input=json.dumps(events).encode() if raw is None else raw,
        capture_output=True,
    )


class SnapshotTests(unittest.TestCase):
    def result(self, *a, **kw):
        r = run(*a, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def reject(self, *a, **kw):
        r = run(*a, **kw)
        self.assertEqual(r.returncode, 2)
        self.assertFalse(r.stdout)

    def test_original_cutoff(self):
        t = self.result()["total"]
        self.assertEqual((t["eligible"], t["due"], t["clear"]), (1,0,1))

    def test_revision_on_day(self):
        t = self.result(cutoff="2026-02-09")["total"]
        self.assertEqual((t["eligible"], t["due"], t["clear"]), (1,1,0))

    def test_late_open_no_snapshot_yet(self):
        t = self.result(cutoff="2026-02-10")["total"]
        self.assertEqual((t["eligible"],t["missing"],t["coverage"]), (2,1,.5))

    def test_late_snapshot(self):
        t = self.result(cutoff="2026-02-11")["total"]
        self.assertEqual((t["eligible"],t["due"],t["clear"],t["coverage"]), (2,1,1,1))

    def test_unknown_excluded_from_due_denominator(self):
        t = self.result(period="2026-02-28",cutoff="2026-02-28")["total"]
        self.assertEqual((t["eligible"],t["observed"],t["missing"],t["due_share_observed"]), (4,2,2,.5))

    def test_weighted_global_rate(self):
        t = self.result(period="2026-02-28",cutoff="2026-03-04")
        self.assertEqual(t["total"]["due_share_observed"],2/3)
        self.assertEqual([x["due_share_observed"] for x in t["cohorts"]],[.5,1])

    def test_idempotent_replay(self):
        self.assertEqual(self.result(),self.result(DEMO+DEMO))

    def test_order_independence(self):
        self.assertEqual(self.result(),self.result(list(reversed(DEMO))))

    def test_future_valid_events_no_leakage(self):
        extra={"id":"future","unit":"X","kind":"open","effective":"2027-01-01","observed":"2027-01-01","state":None}
        self.assertEqual(self.result(),self.result(DEMO+[extra]))

    def test_future_status_mutation_no_leakage(self):
        x=copy.deepcopy(DEMO); x[5]["state"]="clear"
        self.assertEqual(self.result(),self.result(x))

    def test_empty_denominator(self):
        t=self.result([])["total"]
        self.assertEqual(t["eligible"],0)
        self.assertIsNone(t["coverage"])
        self.assertIsNone(t["due_share_observed"])

    def test_observed_zero_distinct_from_clear(self):
        t=self.result(DEMO[:1])["total"]
        self.assertEqual((t["eligible"],t["observed"],t["coverage"]), (1,0,0))
        self.assertIsNone(t["due_share_observed"])

    def test_conflicting_id(self):
        x=copy.deepcopy(DEMO[4]); x["state"]="due"
        self.reject(DEMO+[x])

    def test_ambiguous_same_observation(self):
        x=copy.deepcopy(DEMO[4]); x["id"]="other"
        self.reject(DEMO+[x])

    def test_multiple_opens(self):
        x=copy.deepcopy(DEMO[0]); x.update(id="other",observed="2026-01-03")
        self.reject(DEMO+[x])

    def test_orphan(self):
        self.reject([DEMO[4]])

    def test_early_observation(self):
        x=copy.deepcopy(DEMO); x[4]["observed"]="2026-01-30"
        self.reject(x)

    def test_invalid_format_and_state(self):
        x=copy.deepcopy(DEMO); x[4]["state"]="unknown"
        self.reject(x)
        x=copy.deepcopy(DEMO); x[0]["effective"]="20260102"
        self.reject(x)

    def test_month_end(self):
        self.reject(period="2026-02-27",cutoff="2026-02-28")
        self.reject(cutoff="2026-01-30")

    def test_bad_json(self):
        self.reject(raw=b'[{"id":"a","id":"b"}]')
        self.reject(raw=b'[')

    def test_payload_limit(self):
        self.reject(raw=b' '*(256*1024+1))

    def test_invalid_token_and_schema(self):
        x=copy.deepcopy(DEMO); x[0]["unit"]="A;SELECT"
        self.reject(x)
        x=copy.deepcopy(DEMO); x[0]["extra"]=1
        self.reject(x)

if __name__ == "__main__":
    unittest.main()
