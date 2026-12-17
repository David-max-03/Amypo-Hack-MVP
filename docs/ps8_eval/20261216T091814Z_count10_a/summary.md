# PS8 run count10_a (20261216T091814Z_count10_a)

Code `22148f6` · model qwen2.5-coder:7b (dae161e27b0e) · concurrency 4 · Ollama env: {'OLLAMA_NUM_PARALLEL': '4'} · bank: snapshot (22 questions)

| Metric | Value |
|---|---|
| Wall time | 359.04 s (59.84 s per accepted) |
| Requested / accepted / rejected | 10 / 6 / 4 |
| Regeneration attempts / recovered | 13 / 4 |
| Captured candidates (first / regenerated) · unparseable | 23 (10 / 13) · 0 |
| **Duplicate rate, all candidates (primary)** | **0.5652** (13 of 23; 3 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.7826 |
| Duplicate rate, first attempts only | 0.5 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
| Accepted at the strict margin (semantic ≥ 0.8) | 0.1667 |
| Candidates near-duplicating the seed / the stored bank | 0 / 15 |
| Difficulty matched / distinct scores | 6 / 1 |
| Concept preserved | 6 |
| Answer key present / code | 6 / 6 |
| Strategies | {'constraint': 2, 'parameter': 1, 'scenario': 2, 'structure': 1} |
| Methods | {'auxiliary': 2, 'iterative': 2, 'recursive': 2} |
| Rejection reasons | {'duplicate': 19, 'paraphrase_of_seed': 4, 'solution_method': 2} |
| Contract errors | 0 |
| Capture integrity (returned questions missing from the capture) | 0 |
| Production data unchanged | True |
