| condition | n | atomic_accuracy | sitrep_fact_recall | faithfulness | reports_fully_traceable | tokens_mean | llm_calls_mean | tool_calls_mean | tool_failure_share | repairs | guardrail_redactions | digest_fallbacks | fallback_model_calls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| closed_book | 52 | 0.03 (0.00 to 0.08) | 0.15 (0.08 to 0.26) | 0.20 (0.13 to 0.29) | 0.17 | 301.62 | 1.00 | 0.00 | 0.00 | 0 | 0 | 0 | 0 |
| react | 52 | 1.00 (1.00 to 1.00) | 0.72 (0.62 to 0.82) | 1.00 (0.99 to 1.00) | 0.98 | 4464.62 | 2.90 | 1.90 | 0.00 | 0 | 0 | 0 | 0 |
| multi | 52 | 0.97 (0.92 to 1.00) | 0.64 (0.49 to 0.79) | 1.00 (1.00 to 1.00) | 1.00 | 2476.15 | 3.92 | 1.88 | 0.00 | 2 | 0 | 0 | 0 |
| react_faults | 13 |  | 0.72 (0.62 to 0.82) | 0.98 (0.95 to 1.00) | 0.92 | 9851.38 | 5.31 | 4.31 | 0.00 | 0 | 0 | 0 | 0 |
| multi_faults | 13 |  | 0.64 (0.49 to 0.79) | 1.00 (1.00 to 1.00) | 1.00 | 5044.00 | 6.62 | 4.46 | 0.00 | 2 | 0 | 0 | 0 |
| multi_faults_noretry | 13 |  | 0.41 (0.26 to 0.59) | 1.00 (1.00 to 1.00) | 1.00 | 5616.85 | 7.15 | 4.38 | 0.25 | 10 | 7 | 0 | 0 |
| multi_tight_budget | 13 |  | 0.38 (0.28 to 0.49) | 1.00 (1.00 to 1.00) | 1.00 | 2765.85 | 5.00 | 4.00 | 0.00 | 0 | 0 | 13 | 0 |

| paired difference | mean | 95% interval | n |
|---|---|---|---|
| multi minus closed_book, accuracy | +0.949 | +0.872 to +1.000 | 39 |
| multi minus react, accuracy | -0.026 | -0.077 to +0.000 | 39 |
| multi minus react, report recall | -0.077 | -0.205 to +0.026 | 13 |
| retry minus no retry under faults, recall | +0.231 | +0.077 to +0.410 | 13 |
| faults minus clean, multi recall | +0.000 | +0.000 to +0.000 | 13 |
| faults minus clean, react recall | +0.000 | +0.000 to +0.000 | 13 |
