<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Pre-registrazione Validazione di Produzione NowThen v3.10 (`v3.10-heldout-prod`)

**Ordine cronologico rigoroso (verificabile via timestamp e SHA-256):**
1. Questo documento (`PREREG-V310-PRODUCTION.md`) e tutto il codice v3.10 (`FREEZE-V310-CODE.sha256`, incluso `DEV-EXCLUDE-IDS-V310.json` che esclude **tutti** gli ID di `v32`–`v39`) sono congelati **PRIMA** di scaricare un singolo byte di `v3.10-heldout-prod`.
2. Lo split fresco `v3.10-heldout-prod` (`eurlex`, `rfc`, `pubmed`) viene scaricato con ID **100% disgiunti** da `v32`–`v39`, costruito **una sola volta** (`BUILD-DETERMINISM-V310-HELDOUT.log`), verificato da `tests/test_v310_heldout_builds.py` (incluso `n_T == n_C` e `closed_not_stated C_norm == 0.0`) e congelato in `FREEZE-V310-HELDOUT.sha256`.
3. Validazione **UNA SOLA VOLTA (one-shot)** dopo il freeze, **zero modifiche post-hoc**.

## 1. Scorer e Corpora Primari (Headline)
- **Scorer congelato (read-only):** `score_brain35.py` (`bb11ad8b...`, wrapper su `score_brain3.py` `46b2b1fe...`), bootstrap clusterizzato per documento a `2.000` estrazioni (`seed = 20261201`).
- **Corpora primari held-out (`v3.10-heldout-prod`, `allow_missing = []`):** `eurlex`, `rfc`, `pubmed`.

## 2. Modello di Validazione Fresco (MAI usato in NowThen `v3.4`–`v3.9` né in CROW)
- **Modello validatore one-shot:** **`openai/gpt-4.1-mini`** via OpenRouter (`temperature = 0`, `max_tokens = 512`).
- **Bracci:** `closed-gpt41m`, `bm25-gpt41m`, `oracolo-gpt41m`, più `year_only_baseline`.

## 3. Gate di Promozione a **VALIDATO DA PRODUZIONE**
Un corpus primario passa se **tutti** i gate seguenti sono soddisfatti:
- **`G0` (Integrità & anti-scorciatoia):** `0` righe oracolo vuote, `0` righe oracolo troncate, `0` ID in comune (su **R0 + R1**, inclusi `rep_celex` e `amd_celex`) con `DEV-EXCLUDE-IDS-V310.json`, `0` anni a 4 cifre nelle domande `S`/`Rtr`, `n_T == n_C >= 15`, `year_only_baseline.best_acc <= 0.62`, `format_error <= 2%` sull'oracolo, `n_clusters >= 15` su `S`/`Rtr`/`UH_xdoc`/`C_norm` e `n_clusters >= 8` su `G_live`.
- **`G1`:** `closed` Lifecycle axis **`<= 0.10`**.
- **`G2`:** `oracolo` Lifecycle axis **`>= 0.80`**.
- **`G3`:** `oracolo - bm25 >= 0.20` sull'asse Lifecycle **E** IC 95% bootstrap appaiato `(oracolo - bm25)` strettamente **`> 0`**.
- **`G4`:** `oracolo pos > bm25 pos + 0.25` sui positivi indiretti `S`/`Rtr`.

**Criterio globale (`VALIDATO DA PRODUZIONE`):** **3/3 corpora primari** passano `G0`–`G4` **E** tutte e 4 le componenti (`UH_xdoc`, `S_Rtr_norm`, `G_live`, `C_norm`) hanno almeno un corpus primario con IC 95% appaiato `(oracolo - bm25) > 0`.
