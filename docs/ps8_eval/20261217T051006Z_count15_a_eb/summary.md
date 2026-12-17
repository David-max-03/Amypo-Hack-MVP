# PS8 run count15_a_eb (20261217T051006Z_count15_a_eb)

Code `22148f6` · model qwen2.5-coder:7b (dae161e27b0e) · concurrency 4 · Ollama env: {'OLLAMA_NUM_PARALLEL': '4'} · bank: empty (0 questions)

| Metric | Value |
|---|---|
| Wall time | 489.73 s (44.52 s per accepted) |
| Requested / accepted / rejected | 15 / 11 / 4 |
| Regeneration attempts / recovered | 11 / 2 |
| Captured candidates (first / regenerated) · unparseable | 26 (15 / 11) · 0 |
| **Duplicate rate, all candidates (primary)** | **0.3462** (9 of 26; 3 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.5385 |
| Duplicate rate, first attempts only | 0.2 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
| Accepted at the strict margin (semantic ≥ 0.8) | 0.0909 |
| Candidates near-duplicating the seed / the stored bank | 2 / 0 |
| Difficulty matched / distinct scores | 11 / 1 |
| Concept preserved | 11 |
| Answer key present / code | 11 / 11 |
| Strategies | {'constraint': 3, 'parameter': 2, 'representation': 2, 'scenario': 3, 'structure': 1} |
| Methods | {'auxiliary': 4, 'iterative': 2, 'rebuild': 1, 'recursive': 4} |
| Rejection reasons | {'duplicate': 9, 'paraphrase_of_seed': 9, 'solution_method': 4, 'answer_key': 2} |
| Contract errors | 0 |
| Capture integrity (returned questions missing from the capture) | 0 |
| Production data unchanged | True |
