# PS8 run count10_a_eb (20261217T050406Z_count10_a_eb)

Code `22148f6` · model qwen2.5-coder:7b (dae161e27b0e) · concurrency 4 · Ollama env: {'OLLAMA_NUM_PARALLEL': '4'} · bank: empty (0 questions)

| Metric | Value |
|---|---|
| Wall time | 334.87 s (41.86 s per accepted) |
| Requested / accepted / rejected | 10 / 8 / 2 |
| Regeneration attempts / recovered | 8 / 3 |
| Captured candidates (first / regenerated) · unparseable | 19 (11 / 8) · 0 |
| **Duplicate rate, all candidates (primary)** | **0.5263** (10 of 19; 2 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.7895 |
| Duplicate rate, first attempts only | 0.2727 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
| Accepted at the strict margin (semantic ≥ 0.8) | 0.375 |
| Candidates near-duplicating the seed / the stored bank | 0 / 0 |
| Difficulty matched / distinct scores | 8 / 1 |
| Concept preserved | 8 |
| Answer key present / code | 8 / 8 |
| Strategies | {'constraint': 2, 'parameter': 1, 'representation': 2, 'scenario': 2, 'structure': 1} |
| Methods | {'auxiliary': 2, 'iterative': 3, 'recursive': 3} |
| Rejection reasons | {'solution_method': 6, 'paraphrase_of_seed': 4, 'duplicate': 2, 'answer_key': 2} |
| Contract errors | 0 |
| Capture integrity (returned questions missing from the capture) | 0 |
| Production data unchanged | True |
