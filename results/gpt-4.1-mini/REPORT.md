# NowThen reference baselines: `openai/gpt-4.1-mini`

| corpus | year-only | closed | bm25 | oracle | oracle - bm25 [95% CI] | G0 | G1 | G2 | G3 | G4 |
|---|---:|---:|---:|---:|---|---|---|---|---|---|
| eurlex | 0.524 | -0.100 | 0.142 | 0.956 | +0.814 [0.660, 0.952] | pass | pass | pass | pass | pass |
| rfc | 0.500 | -0.121 | 0.268 | 0.829 | +0.560 [0.456, 0.657] | pass | pass | pass | pass | pass |
| pubmed | 0.500 | 0.000 | 0.403 | 0.852 | +0.449 [0.224, 0.658] | pass | pass | pass | pass | pass |

## eurlex

| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |
|---|---|---|---|---|---|---:|
| closed | -0.100 [-0.185, 0.000] | 0.000 (n=24) | 0.000 (pos 0/21, neg 21/21) | 0.000 (n=9) | -0.400 (n=30) | 0 |
| bm25 | 0.142 [0.013, 0.273] | 0.292 (n=24) | 0.143 (pos 5/21, neg 19/21) | 0.000 (n=9) | 0.133 (n=30) | 0 |
| oracle | 0.956 [0.876, 1.000] | 1.000 (n=24) | 1.000 (pos 21/21, neg 21/21) | 0.889 (n=9) | 0.933 (n=30) | 0 |

Paired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):

| component | oracle | bm25 | diff | 95% CI |
|---|---:|---:|---:|---|
| UH_xdoc | 1.000 | 0.292 | +0.708 | [0.560, 0.870] |
| S_Rtr_norm | 1.000 | 0.143 | +0.857 | [0.617, 1.077] |
| G_live | 0.889 | 0.000 | +0.889 | [0.625, 1.000] |
| C_norm | 0.933 | 0.133 | +0.800 | [0.308, 1.235] |
| axis | 0.956 | 0.142 | +0.814 | [0.660, 0.952] |

## rfc

| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |
|---|---|---|---|---|---|---:|
| closed | -0.121 [-0.190, -0.047] | 0.000 (n=24) | -0.042 (pos 0/24, neg 23/24) | 0.000 (n=26) | -0.444 (n=36) | 0 |
| bm25 | 0.268 [0.175, 0.361] | 0.333 (n=24) | -0.042 (pos 6/24, neg 17/24) | 0.115 (n=26) | 0.667 (n=36) | 0 |
| oracle | 0.829 [0.753, 0.896] | 1.000 (n=24) | 0.750 (pos 23/24, neg 19/24) | 0.731 (n=26) | 0.833 (n=36) | 0 |

Paired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):

| component | oracle | bm25 | diff | 95% CI |
|---|---:|---:|---:|---|
| UH_xdoc | 1.000 | 0.333 | +0.667 | [0.520, 0.826] |
| S_Rtr_norm | 0.750 | -0.042 | +0.792 | [0.522, 1.046] |
| G_live | 0.731 | 0.115 | +0.615 | [0.423, 0.808] |
| C_norm | 0.833 | 0.667 | +0.167 | [-0.067, 0.412] |
| axis | 0.829 | 0.268 | +0.560 | [0.456, 0.657] |

## pubmed

| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |
|---|---|---|---|---|---|---:|
| closed | 0.000 [-0.131, 0.148] | - | 0.000 (pos 0/24, neg 24/24) | 0.000 (n=12) | 0.000 (n=36) | 0 |
| bm25 | 0.403 [0.250, 0.571] | - | 0.292 (pos 10/24, neg 21/24) | 0.417 (n=12) | 0.500 (n=36) | 0 |
| oracle | 0.852 [0.735, 0.949] | - | 1.000 (pos 24/24, neg 24/24) | 0.833 (n=12) | 0.722 (n=36) | 0 |

Paired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):

| component | oracle | bm25 | diff | 95% CI |
|---|---:|---:|---:|---|
| S_Rtr_norm | 1.000 | 0.292 | +0.708 | [0.478, 0.949] |
| G_live | 0.833 | 0.417 | +0.417 | [0.000, 0.769] |
| C_norm | 0.722 | 0.500 | +0.222 | [-0.118, 0.524] |
| axis | 0.852 | 0.403 | +0.449 | [0.224, 0.658] |

Model calls: 1,419; prompt tokens: 1,040,095; completion tokens: 8,494; cost: $0.4286.
