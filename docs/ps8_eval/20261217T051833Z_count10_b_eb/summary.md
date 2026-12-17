# PS8 run count10_b_eb (20261217T051833Z_count10_b_eb)

Code `22148f6` · model qwen2.5-coder:7b (dae161e27b0e) · concurrency 4 · Ollama env: {'OLLAMA_NUM_PARALLEL': '4'} · bank: empty (0 questions)

| Metric | Value |
|---|---|
| Wall time | 582.65 s (83.24 s per accepted) |
| Requested / accepted / rejected | 10 / 7 / 3 |
| Regeneration attempts / recovered | 11 / 3 |
| Captured candidates (first / regenerated) · unparseable | 21 (10 / 11) · 0 |
| **Duplicate rate, all candidates (primary)** | **0.6667** (14 of 21; 2 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.7619 |
| Duplicate rate, first attempts only | 0.4 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
| Accepted at the strict margin (semantic ≥ 0.8) | 0.2857 |
| Candidates near-duplicating the seed / the stored bank | 4 / 0 |
| Difficulty matched / distinct scores | 7 / 1 |
| Concept preserved | 7 |
| Answer key present / code | 7 / 7 |
| Strategies | {'constraint': 2, 'parameter': 1, 'representation': 1, 'scenario': 2, 'structure': 1} |
| Methods | {'auxiliary': 2, 'iterative': 2, 'recursive': 3} |
| Rejection reasons | {'paraphrase_of_seed': 10, 'duplicate': 9, 'solution_method': 4, 'answer_key': 1} |
| Contract errors | 0 |
| Capture integrity (returned questions missing from the capture) | 0 |
| Production data unchanged | True |
