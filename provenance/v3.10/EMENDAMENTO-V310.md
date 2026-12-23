<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Emendamento & Datasheet v3.10 — NowThen Held-Out di Produzione (`v3.10-heldout-prod`)

Lo split `v3.9-heldout-prod` rimane **congelato e registrato onestamente** (`NON PROMOSSO` solo per `G1`: `oracolo = 0.935 / 0.853 / 0.872` su `eurlex / rfc / pubmed`, 3/3 PASS su `G0`, `G2`, `G3`, `G4` e 4/4 componenti `IC 95% > 0`, `0` format errors, `S.status = 100%` su tutti e 3 i corpora).

L'unica causa di `G1 FAIL` su `eurlex` (`0.137`) e `rfc` (`0.127`) in `v3.9` è aritmetica: in `score_brain35.py` congelato, `C_norm = 2 * acc(C ∪ T) - 1`, per cui lo sbilanciamento `n_C = 24` vs `n_T = 7` regala a un risponditore cieco `NOT STATED` `C_norm = (24-7)/31 = 0.548` (`0.548/4 = 0.137`) pur con `0/24 UH`, `0/22 S_pos`, `0/17 G_live`, `0/7 T`. Inoltre in `rfc` `S.conf` la doppia negazione `"has not been obsoleted?"` ha indotto `10/24` risposte `"NO"` su RFC `current` (`S.status = 47/47 = 100%`).

Senza ritoccare `v3.9`, `v3.10-heldout-prod` esclude **tutti gli ID di `v32`–`v39`** (`DEV-EXCLUDE-IDS-V310.json`) e introduce 2 correzioni strutturali mirate:
1. **Bilanciamento esatto 1:1 tra `T` e `C` (`n_T == n_C`):** mantiene la purezza completa della famiglia di unità di `v3.9` (estendendo gli estrattori a numeri a 1 cifra `!= 0` + `weeks` su EUR-Lex e `minutes` su RFC), garantendo `n_T == n_C >= 12` (così un risponditore cieco `NOT STATED` ha `C_norm == 0.000` esatto, verificato in `pytest`).
2. **Polarità positiva su `S.conf`:** `"is still IN FORCE (not repealed)?"`, `"is still CURRENT (not obsoleted)?"`, `"is still VALID (not retracted)?"`, eliminando l'ambiguità della domanda negativa.
3. **Validatore one-shot fresco:** **`openai/gpt-4.1-mini`** (`temperature=0`, `max_tokens=512`, modello non-thinking di famiglia OpenAI mai usato in `v3.4`–`v3.9` né in CROW).
