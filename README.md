# Cohort Snapshot Lab

Projeto de estudo desenvolvido com assistência de IA.

Não representa experiência profissional nem autoria independente do estudante. Todos os registros são sintéticos, sem dados pessoais, decisões de crédito, recomendações individuais, pontuação de risco ou conexões externas.

## Problema
Uma coorte histórica pode parecer diferente se eventos tardios forem tratados como se já fossem conhecidos na data original. Relatórios devem separar competência (data efetiva) e conhecimento (data de observação). O exemplo usa entidades abstratas e situações mensais fictícias: `clear` ou `due`, sem valores monetários. Compare um fechamento original com uma reconstrução posterior do mesmo mês.

## Executar
Python 3.10+ e biblioteca padrão (SQLite com funções de janela).
```bash
python -B snapshot.py --period 2026-01-31 --as-of 2026-01-31 < demo.json
python -B snapshot.py --period 2026-01-31 --as-of 2026-02-11 < demo.json
python -B snapshot.py --period 2026-02-28 --as-of 2026-03-04 < demo.json
python -B -m unittest -v
```

* `period` é o último dia do mês observado; `as-of` é a data inclusiva do conhecimento, não anterior ao fechamento. Datas são dias civis, sem horário/fuso.
* Uma abertura por entidade, data efetiva fixa. Uma abertura conhecida no corte e efetiva até o fim do mês define a elegibilidade. A coorte é o mês de abertura.
* Um snapshot mensal usa o último dia do mês como competência. Revisões são ordenadas por observação e a última conhecida no corte substitui a anterior. Não há carregamento implícito do estado anterior: sem registro para a competência, a situação é desconhecida.
* Mesma ID/payload é replay idempotente. Conflitos de ID, revisões com o mesmo instante civil e múltiplas aberturas são rejeitados. O lote inteiro é validado antes de produzir resultado; um futuro evento inválido invalida o lote (não há quarentena), mas eventos futuros válidos não modificam a agregação histórica. Limite de 256 KiB e 2.000 eventos.
* SQL parametrizado, tabelas temporárias em memória, janela por entidade e consulta em modo somente leitura. Saída exclusivamente agregada: elegíveis, observados, ausentes, clear e due. Reconciliação observados + ausentes = elegíveis, clear + due = observados. Cobertura = observados/elegíveis. Proporção due = due/observados, não inclui desconhecidos; nulo se denominador zero. Total ponderado pelas contagens, nunca média das taxas de coorte.

### Resultado esperado
Janeiro no próprio fechamento: 1 elegível, 1 observado clear. Em 09/02 surge revisão de A para due; em 10/02 conhece-se abertura B (2 elegíveis, 1 observado); em 11/02 chega o snapshot de B (2 elegíveis/observados, 1 due). Fevereiro reconstruído em 04/03 tem 4 elegíveis, 3 observados, 2 due, 1 clear, 1 desconhecido, cobertura 75%, proporção due 2/3. Janeiro continua reproduzível no corte inicial.

## Limites
A data observada é declarada no arquivo, não verificada independentemente. O modelo não conhece fechamentos, cancelamentos, horários, retenção, revisões de abertura, períodos de maturação econômica ou anonimização comprovada sobre dado real. Nenhum resultado estima inadimplência real ou serve para aprovação, recusa ou precificação de crédito. Coortes pequenas são somente sintéticas. Sem persistência, concorrência, acessos externos ou execução em produção.

## Exercícios (desenvolvimento próprio)
1. Acrescente idade da coorte em meses e uma visão triangular competência × coorte; escreva teste para virada de ano.
2. Modele cancelamento de abertura e revisão bitemporal da data efetiva. Defina conflito em empate e demonstre que um evento de amanhã não altera o corte anterior.
3. Construa um oráculo Python independente sem SQL e compare 300 lotes sintéticos por seed, incluindo reordenação e duplicatas.
4. Adicione comparação agregada entre dois cortes, reconciliando a diferença de denominador e situação em categorias mutuamente exclusivas. Use somente dados sintéticos, não retorne IDs.
5. Escreva testes para a diferença entre cobertura baixa e indicador igual a zero; produza CSV agregado para visualização, sem ferramenta externa obrigatória.
