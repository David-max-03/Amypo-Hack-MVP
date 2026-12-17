# PS8 run count30_eb (20261217T061017Z_count30_eb)

Code `22148f6` · model qwen2.5-coder:7b (dae161e27b0e) · concurrency 4 · Ollama env: {'OLLAMA_NUM_PARALLEL': '4'} · bank: empty (0 questions)

| Metric | Value |
|---|---|
| Wall time | 972.73 s (37.41 s per accepted) |
| Requested / accepted / rejected | 30 / 26 / 4 |
| Regeneration attempts / recovered | 20 / 10 |
| Captured candidates (first / regenerated) · unparseable | 50 (30 / 20) · 0 |
| **Duplicate rate, all candidates (primary)** | **0.4** (20 of 50; 0 match their own lineage) |
| Duplicate rate, all candidates, symmetric | 0.56 |
| Duplicate rate, first attempts only | 0.3333 |
| Duplicate rate returned by the API (accepted only) | 0.0 (recomputed 0.0) |
| Accepted at the strict margin (semantic ≥ 0.8) | 0.3077 |
| Candidates near-duplicating the seed / the stored bank | 3 / 0 |
| Difficulty matched / distinct scores | 26 / 1 |
| Concept preserved | 26 |
| Answer key present / code | 26 / 26 |
| Strategies | {'constraint': 6, 'parameter': 6, 'representation': 3, 'scenario': 6, 'structure': 5} |
| Methods | {'auxiliary': 7, 'iterative': 7, 'rebuild': 5, 'recursive': 7} |
| Rejection reasons | {'duplicate': 22, 'paraphrase_of_seed': 5, 'solution_method': 5, 'concept_or_objective': 2, 'answer_key': 2} |
| Contract errors | 0 |
| Capture integrity (returned questions missing from the capture) | 0 |
| Production data unchanged | True |
