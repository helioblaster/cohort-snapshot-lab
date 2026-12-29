"""Synthetic cohort reporting with separate effective and observation dates."""
import argparse
import calendar
import datetime as dt
import json
import re
import sqlite3
import sys

MAX_BYTES = 256 * 1024
MAX_EVENTS = 2000
TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,40}\Z")


def day(value):
    if not isinstance(value, str):
        raise ValueError("date must be YYYY-MM-DD")
    parsed = dt.date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("date must be YYYY-MM-DD")
    return parsed


def end_of_month(d):
    return d.day == calendar.monthrange(d.year, d.month)[1]


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_events(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("input too large")
    records = json.loads(raw, object_pairs_hook=strict_object)
    if not isinstance(records, list) or len(records) > MAX_EVENTS:
        raise ValueError("expected bounded event array")
    seen, natural, opens = {}, {}, {}
    for r in records:
        if not isinstance(r, dict) or set(r) != {"id", "unit", "kind", "effective", "observed", "state"}:
            raise ValueError("invalid schema")
        if any(not isinstance(r[k], str) or not TOKEN.fullmatch(r[k]) for k in ("id", "unit")):
            raise ValueError("invalid synthetic token")
        effective, observed = day(r["effective"]), day(r["observed"])
        if observed < effective:
            raise ValueError("observation before effective date")
        kind, state = r["kind"], r["state"]
        if kind == "open":
            if state is not None:
                raise ValueError("open requires null state")
        elif kind == "snapshot":
            if not end_of_month(effective) or state not in ("clear", "due"):
                raise ValueError("invalid monthly snapshot")
        else:
            raise ValueError("unknown kind")
        if r["id"] in seen:
            if seen[r["id"]] != r:
                raise ValueError("conflicting event id")
            continue
        signature = (r["unit"], kind, r["effective"], r["observed"])
        if signature in natural:
            raise ValueError("ambiguous duplicate revision")
        natural[signature] = r["id"]
        if kind == "open":
            if r["unit"] in opens:
                raise ValueError("multiple opens")
            opens[r["unit"]] = effective
        seen[r["id"]] = r
    for r in seen.values():
        if r["kind"] == "snapshot":
            opening = opens.get(r["unit"])
            if opening is None or opening > day(r["effective"]):
                raise ValueError("snapshot without valid opening")
    return list(seen.values())


QUERY = """
WITH eligible AS (
    SELECT unit, substr(effective, 1, 7) AS cohort
    FROM events
    WHERE kind = 'open' AND effective <= :period AND observed <= :cutoff
),
known AS (
    SELECT unit, state,
           row_number() OVER (PARTITION BY unit ORDER BY observed DESC) AS rn
    FROM events
    WHERE kind = 'snapshot' AND effective = :period AND observed <= :cutoff
)
SELECT e.cohort, count(*) AS eligible,
       count(k.state) AS observed,
       sum(CASE WHEN k.state = 'due' THEN 1 ELSE 0 END) AS due,
       sum(CASE WHEN k.state = 'clear' THEN 1 ELSE 0 END) AS clear
FROM eligible e
LEFT JOIN known k ON k.unit = e.unit AND k.rn = 1
GROUP BY e.cohort ORDER BY e.cohort
"""


def summarize(raw, period, cutoff):
    e, asof = day(period), day(cutoff)
    if not end_of_month(e) or asof < e:
        raise ValueError("cutoff must be >= month end")
    rows = read_events(raw)
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE events (id TEXT PRIMARY KEY, unit TEXT NOT NULL, kind TEXT NOT NULL, effective TEXT NOT NULL, observed TEXT NOT NULL, state TEXT)")
        db.executemany("INSERT INTO events VALUES (:id,:unit,:kind,:effective,:observed,:state)", rows)
        db.execute("PRAGMA query_only=ON")
        params = {"period": period, "cutoff": cutoff}
        groups = db.execute(QUERY, params).fetchall()
        denominator = db.execute("SELECT count(*) FROM events WHERE kind='open' AND effective<=:period AND observed<=:cutoff", params).fetchone()[0]
    def record(cohort, eligible, observed, due, clear):
        if not (0 <= due <= observed <= eligible and due + clear == observed):
            raise RuntimeError("unreconciled counts")
        return dict(cohort=cohort, eligible=eligible, observed=observed,
                    missing=eligible-observed, due=due, clear=clear,
                    coverage=observed/eligible if eligible else None,
                    due_share_observed=due/observed if observed else None)
    cohort_rows = [record(*g) for g in groups]
    totals = record("ALL", *[sum(g[i] for g in groups) for i in range(1, 5)])
    if totals["eligible"] != denominator:
        raise RuntimeError("unreconciled denominator")
    return dict(period_end=period, known_as_of=cutoff, cohorts=cohort_rows, total=totals)


def main():
    parser = argparse.ArgumentParser(description="Relatório agregado de coortes sintéticas")
    parser.add_argument("--period", required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        result = summarize(raw, args.period, args.as_of)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, UnicodeError, RecursionError, sqlite3.Error, RuntimeError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
