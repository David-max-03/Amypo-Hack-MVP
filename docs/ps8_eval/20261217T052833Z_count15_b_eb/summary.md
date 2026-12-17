# PS8 run count15_b_eb (20261217T052833Z_count15_b_eb)

Code `22148f6` · model qwen2.5-coder:7b (dae161e27b0e) · concurrency 4 · Ollama env: {'OLLAMA_NUM_PARALLEL': '4'} · bank: empty (0 questions)

| Metric | Value |
|---|---|
| Wall time | 452.73 s (45.27 s per accepted) |
| Requested / accepted / rejected | 15 / 10 / 5 |
| Regeneration attempts / recovered | 12 / 1 |
| Captured candidates (first / regenerated) · unparseable | 28 (16 / 12) · 0 |
| **Duplicate rate, all candidates (primary)** | **0.4286** (12 of 28; 1 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.6786 |
| Duplicate rate, first attempts only | 0.25 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
| Accepted at the strict margin (semantic ≥ 0.8) | 0.2 |
| Candidates near-duplicating the seed / the stored bank | 3 / 0 |
| Difficulty matched / distinct scores | 10 / 1 |
| Concept preserved | 10 |
| Answer key present / code | 10 / 10 |
| Strategies | {'constraint': 3, 'parameter': 2, 'representation': 2, 'scenario': 2, 'structure': 1} |
| Methods | {'auxiliary': 2, 'iterative': 3, 'rebuild': 1, 'recursive': 4} |
| Rejection reasons | {'duplicate': 19, 'solution_method': 8, 'paraphrase_of_seed': 5} |
| Contract errors | 0 |
| Capture integrity (returned questions missing from the capture) | 0 |
| Production data unchanged | True |
