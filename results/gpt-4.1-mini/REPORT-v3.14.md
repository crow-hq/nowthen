# NowThen reference baselines: `openai/gpt-4.1-mini`

Scorer v3.14 (docs/scoring-corrections.md). The criteria G0-G4 were pre-registered for the scorer v3.10 (REPORT.md); here they are descriptive.

| corpus | year-only | closed | bm25 | oracle | oracle - bm25 [95% CI] | G0 | G1 | G2 | G3 | G4 |
|---|---:|---:|---:|---:|---|---|---|---|---|---|
| eurlex | 0.524 | -0.100 | 0.145 | 0.956 | +0.810 [0.649, 0.944] | pass | pass | pass | pass | pass |
| rfc | 0.500 | -0.121 | 0.316 | 0.853 | +0.537 [0.427, 0.645] | pass | pass | pass | pass | pass |
| pubmed | 0.500 | 0.000 | 0.421 | 0.870 | +0.449 [0.224, 0.658] | pass | pass | pass | pass | pass |

## eurlex

| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |
|---|---|---|---|---|---|---:|
| closed | -0.100 [-0.185, 0.000] | 0.000 (n=23) | 0.000 (pos 0/21, neg 21/21) | 0.000 (n=9) | -0.400 (n=30) | 0 |
| bm25 | 0.145 [0.019, 0.276] | 0.304 (n=23) | 0.143 (pos 5/21, neg 19/21) | 0.000 (n=9) | 0.133 (n=30) | 0 |
| oracle | 0.956 [0.883, 1.000] | 1.000 (n=23) | 1.000 (pos 21/21, neg 21/21) | 0.889 (n=9) | 0.933 (n=30) | 0 |

Paired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):

| component | oracle | bm25 | diff | 95% CI |
|---|---:|---:|---:|---|
| UH_xdoc | 1.000 | 0.304 | +0.696 | [0.529, 0.867] |
| S_Rtr_norm | 1.000 | 0.143 | +0.857 | [0.596, 1.080] |
| G_live | 0.889 | 0.000 | +0.889 | [0.625, 1.000] |
| C_norm | 0.933 | 0.133 | +0.800 | [0.296, 1.241] |
| axis | 0.956 | 0.145 | +0.810 | [0.649, 0.944] |

## rfc

| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |
|---|---|---|---|---|---|---:|
| closed | -0.121 [-0.190, -0.047] | 0.000 (n=24) | -0.042 (pos 0/13, neg 23/24) | 0.000 (n=26) | -0.444 (n=36) | 0 |
| bm25 | 0.316 [0.218, 0.413] | 0.333 (n=24) | 0.093 (pos 5/13, neg 17/24) | 0.115 (n=26) | 0.722 (n=36) | 0 |
| oracle | 0.853 [0.777, 0.922] | 1.000 (n=24) | 0.792 (pos 13/13, neg 19/24) | 0.731 (n=26) | 0.889 (n=36) | 0 |

Paired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):

| component | oracle | bm25 | diff | 95% CI |
|---|---:|---:|---:|---|
| UH_xdoc | 1.000 | 0.333 | +0.667 | [0.520, 0.826] |
| S_Rtr_norm | 0.792 | 0.093 | +0.699 | [0.395, 1.000] |
| G_live | 0.731 | 0.115 | +0.615 | [0.423, 0.808] |
| C_norm | 0.889 | 0.722 | +0.167 | [-0.067, 0.412] |
| axis | 0.853 | 0.316 | +0.537 | [0.427, 0.645] |

## pubmed

| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |
|---|---|---|---|---|---|---:|
| closed | 0.000 [-0.131, 0.148] | - | 0.000 (pos 0/24, neg 24/24) | 0.000 (n=12) | 0.000 (n=36) | 0 |
| bm25 | 0.421 [0.270, 0.583] | - | 0.292 (pos 10/24, neg 21/24) | 0.417 (n=12) | 0.556 (n=36) | 0 |
| oracle | 0.870 [0.756, 0.963] | - | 1.000 (pos 24/24, neg 24/24) | 0.833 (n=12) | 0.778 (n=36) | 0 |

Paired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):

| component | oracle | bm25 | diff | 95% CI |
|---|---:|---:|---:|---|
| S_Rtr_norm | 1.000 | 0.292 | +0.708 | [0.478, 0.949] |
| G_live | 0.833 | 0.417 | +0.417 | [0.000, 0.769] |
| C_norm | 0.778 | 0.556 | +0.222 | [-0.118, 0.524] |
| axis | 0.870 | 0.421 | +0.449 | [0.224, 0.658] |

Model calls: 1,419; prompt tokens: 1,040,095; completion tokens: 8,494; cost: $0.4286.
