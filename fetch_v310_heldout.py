# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unified polite fetcher for NowThen v3.10 Held-Out (`v3.10-heldout-prod`) — strictly disjoint from v32..v39!"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

V3 = Path(__file__).resolve().parent
for p in (str(V3), str(V3 / "heldout-eurlex"), str(V3 / "corpus4-pubmed")):
    if p not in sys.path:
        sys.path.insert(0, p)

import fetch_eurlex2 as FE  # noqa: E402
import fetch_v38_heldout as F38  # noqa: E402
import pubmed_jats as J  # noqa: E402
import v37_common as C37  # noqa: E402

UA = "Mozilla/5.0 (compatible; research-script)"


def load_excl() -> dict[str, set]:
    raw = json.loads((V3 / "DEV-EXCLUDE-IDS-V310.json").read_text(encoding="utf-8"))
    return {"celex": set(raw["celex"]), "rfcs": {int(x) for x in raw["rfcs"]}, "pmcs": set(raw["pmcs"])}


def fetch_eurlex() -> None:
    here = V3 / "heldout-eurlex" / "v310_heldout"
    raw_dir = here / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    excl = load_excl()["celex"]
    print(f"[eurlex-v310] excluding {len(excl)} v32..v39 CELEX IDs", flush=True)

    rep_rows = json.loads((V3 / "heldout-eurlex/v38_heldout/raw/sparql_rep_v38.json").read_text(encoding="utf-8"))
    inf_rows = json.loads((V3 / "heldout-eurlex/v38_heldout/raw/sparql_inf_v38.json").read_text(encoding="utf-8"))
    amd_cache = raw_dir / "sparql_amd_v310.json"
    if amd_cache.exists():
        amd_rows = json.loads(amd_cache.read_text(encoding="utf-8"))
    else:
        amd_rows = []
        for yr in range(2009, 2024):
            q = f"""
SELECT DISTINCT ?celex ?amd_celex ?amd_date ?doc_date ?title ?amd_title WHERE {{
  ?a cdm:resource_legal_amends_resource_legal ?w .
  ?w cdm:resource_legal_id_celex ?celex .
  FILTER(STRSTARTS(STR(?celex), "3{yr}"))
  FILTER(REGEX(STR(?celex), "^3{yr}[RL][0-9]{{4}}$"))
  ?a cdm:resource_legal_id_celex ?amd_celex .
  FILTER(REGEX(STR(?amd_celex), "^320(1[2-9]|2[0-6])[RL][0-9]{{4}}$"))
  ?w cdm:resource_legal_in-force "true"^^<http://www.w3.org/2001/XMLSchema#boolean> .
  ?w cdm:work_date_document ?doc_date .
  OPTIONAL {{ ?a cdm:work_date_document ?amd_date }}
  ?e cdm:expression_belongs_to_work ?w .
  ?e cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> .
  ?e cdm:expression_title ?title .
  ?ea cdm:expression_belongs_to_work ?a .
  ?ea cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> .
  ?ea cdm:expression_title ?amd_title .
}} LIMIT 45
"""
            try:
                amd_rows.extend(FE.sparql(q, timeout=60))
            except Exception as e:
                print(f"  [eurlex-v310] amd year {yr} skip: {e}", flush=True)
        amd_cache.write_text(json.dumps(amd_rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

    rep_all = {r["celex"] for r in rep_rows}
    inf_rows = [r for r in inf_rows if r["celex"] not in rep_all]
    amd_rows = [r for r in amd_rows if r["celex"] not in rep_all]

    def fetch_xhtml(c: str) -> bytes | None:
        fn = f"{c}__en.xhtml"
        dest = raw_dir / fn
        if dest.exists():
            return dest.read_bytes()
        time.sleep(0.45)
        url = FE.RESOURCE + c
        try:
            b = FE.http(url, headers={"Accept": "application/xhtml+xml, text/html", "Accept-Language": "eng"}, timeout=90, retries=2)
            dest.write_bytes(b)
            with (here / "requests.jsonl").open("a", encoding="utf-8", newline="\n") as lf:
                lf.write(json.dumps({"url": url, "celex": c, "status": 200, "sha256": C37.sha_bytes(b), "bytes": len(b), "file": fn}) + "\n")
            return b
        except Exception:
            return None

    def valid_act(b: bytes | None) -> bool:
        if not b or len(b) < 3500:
            return False
        t = F38.strip_html(b)
        return 3000 <= len(t) <= 180000 and "Article 1" in t and "Article 2" in t

    used = set(excl)

    def dedup(rows, salt):
        seen, out = set(), []
        for r in rows:
            c = r["celex"]
            if c in used or c in seen:
                continue
            seen.add(c)
            out.append(r)
        out.sort(key=lambda r: C37.sha_bytes(f"v310-{salt}|{r['celex']}"))
        return out

    rep_kept, yt_cnt = [], Counter()
    for r in dedup(rep_rows, "rep"):
        if len(rep_kept) >= 24:
            break
        c = r["celex"]
        rc = r["rep_celex"]
        yr = int(str(r.get("doc_date", c[1:5]))[:4])
        at = "Regulation" if c[5] == "R" else "Directive"
        if rc in used or rc == c or yt_cnt[(yr, at)] >= 3 or not valid_act(fetch_xhtml(c)):
            continue
        used.update((c, rc))
        yt_cnt[(yr, at)] += 1
        rep_kept.append({
            "celex": c, "year": yr, "doc_date": r.get("doc_date", f"{yr}-01-01"), "act_type": at,
            "title_en": re.sub(r"\s+", " ", r["title"]).strip()[:220],
            "rep_celex": r["rep_celex"], "rep_date": r.get("rep_date") or "",
            "rep_title": re.sub(r"\s+", " ", r["rep_title"]).strip()[:220], "file": f"{c}__en.xhtml",
        })

    inf_by_yt: dict[tuple[int, str], list[dict]] = {}
    for r in dedup(inf_rows, "inf"):
        c = r["celex"]
        yr = int(str(r.get("doc_date", c[1:5]))[:4])
        at = "Regulation" if c[5] == "R" else "Directive"
        inf_by_yt.setdefault((yr, at), []).append(r)

    inf_kept = []
    for (yr, at), cnt in sorted(yt_cnt.items()):
        got = 0
        cands = list(inf_by_yt.get((yr, at), [])) + [r for d in (-1, 1, -2, 2) for r in inf_by_yt.get((yr + d, at), [])]
        for r in cands:
            if got >= cnt:
                break
            c = r["celex"]
            if c in used or not valid_act(fetch_xhtml(c)):
                continue
            y_act = int(str(r.get("doc_date", c[1:5]))[:4])
            used.add(c)
            inf_kept.append({
                "celex": c, "year": y_act, "doc_date": r.get("doc_date", f"{y_act}-01-01"),
                "act_type": "Regulation" if c[5] == "R" else "Directive",
                "title_en": re.sub(r"\s+", " ", r["title"]).strip()[:220], "file": f"{c}__en.xhtml",
            })
            got += 1

    amd_kept, used_amd = [], set()
    for r in dedup(amd_rows, "amd"):
        if len(amd_kept) >= 24:
            break
        c, ac = r["celex"], r["amd_celex"]
        if c in used or ac in used or ac in used_amd or ac == c or not valid_act(fetch_xhtml(c)):
            continue
        yr = int(str(r.get("doc_date", c[1:5]))[:4])
        at = "Regulation" if c[5] == "R" else "Directive"
        used.update((c, ac))
        used_amd.add(ac)
        amd_kept.append({
            "celex": c, "year": yr, "doc_date": r.get("doc_date", f"{yr}-01-01"), "act_type": at,
            "title_en": re.sub(r"\s+", " ", r["title"]).strip()[:220],
            "amd_celex": ac, "amd_date": r.get("amd_date") or "",
            "amd_title": re.sub(r"\s+", " ", r["amd_title"]).strip()[:220], "file": f"{c}__en.xhtml",
        })

    manifest = {"split": "v3.10-heldout-prod", "corpus": "eurlex", "repealed": rep_kept, "in_force": inf_kept, "amended": amd_kept}
    (here / "manifest_v310_heldout.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"[eurlex-v310] DONE: rep={len(rep_kept)}, inf={len(inf_kept)}, amd={len(amd_kept)}", flush=True)


def fetch_rfc() -> None:
    here = V3 / "corpus3-ietf-rfc" / "v310_heldout"
    raw_dir = here / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    excl = load_excl()["rfcs"]
    print(f"[rfc-v310] excluding {len(excl)} v32..v39 RFC numbers", flush=True)

    tree = ET.parse(V3 / "corpus3-ietf-rfc" / "raw" / "www.rfc-editor.org_rfc-index.xml")
    root = tree.getroot()
    ns = root.tag.split("}")[0] + "}" if "}" in root.tag else ""
    rfcs = {}
    for e in root.findall(f"{ns}rfc-entry"):
        m = re.fullmatch(r"RFC(\d+)", e.findtext(f"{ns}doc-id", ""))
        if not m:
            continue
        num = int(m.group(1))
        dt = e.find(f"{ns}date")
        mon = dt.findtext(f"{ns}month", "") if dt is not None else ""
        yr = dt.findtext(f"{ns}year", "") if dt is not None else ""
        rfcs[num] = {
            "num": num, "title": " ".join((e.findtext(f"{ns}title") or "").split()),
            "stream": e.findtext(f"{ns}stream", ""), "status": e.findtext(f"{ns}current-status", ""),
            "pages": int(e.findtext(f"{ns}page-count", "999") or "999"),
            "date": f"{mon} {yr}".strip(), "year": int(yr) if yr.isdigit() else 0,
            "obsoleted_by": [int(x.text[3:]) for x in e.findall(f"{ns}obsoleted-by/{ns}doc-id") if x.text and re.fullmatch(r"RFC\d+", x.text)],
            "updated_by": [int(x.text[3:]) for x in e.findall(f"{ns}updated-by/{ns}doc-id") if x.text and re.fullmatch(r"RFC\d+", x.text)],
        }

    def fetch_txt(num: int) -> str | None:
        fn = f"rfc{num}.txt"
        dest = raw_dir / fn
        if dest.exists():
            return dest.read_text(encoding="utf-8", errors="replace")
        time.sleep(0.3)
        url = f"https://www.rfc-editor.org/rfc/rfc{num}.txt"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                b = r.read()
            dest.write_bytes(b)
            with (here / "requests.jsonl").open("a", encoding="utf-8", newline="\n") as lf:
                lf.write(json.dumps({"url": url, "rfc": num, "status": 200, "sha256": C37.sha_bytes(b), "bytes": len(b), "file": fn}) + "\n")
            return b.decode("utf-8", errors="replace")
        except Exception:
            return None

    used = set(excl)
    obs_cands = [
        (n, m["obsoleted_by"][0], m, rfcs[m["obsoleted_by"][0]])
        for n, m in sorted(rfcs.items())
        if n not in used and m["stream"] == "IETF" and 1998 <= m["year"] <= 2021 and 8 <= m["pages"] <= 55
        and len(m["obsoleted_by"]) == 1 and m["obsoleted_by"][0] in rfcs and m["obsoleted_by"][0] not in used
        and rfcs[m["obsoleted_by"][0]]["stream"] == "IETF" and rfcs[m["obsoleted_by"][0]]["pages"] <= 75
        and not rfcs[m["obsoleted_by"][0]]["obsoleted_by"]
    ]
    obs_cands.sort(key=lambda x: C37.sha_bytes(f"v310-rfc-obs|{x[0]}"))
    obs_kept, yr_cnt = [], Counter()
    for a, b, ma, mb in obs_cands:
        if len(obs_kept) >= 24:
            break
        if a in used or b in used or yr_cnt[ma["year"]] >= 2:
            continue
        ta, tb = fetch_txt(a), fetch_txt(b)
        if not (ta and tb and 6000 <= len(ta) <= 150000 and 6000 <= len(tb) <= 150000 and str(a) in tb[:3000]):
            continue
        used.update((a, b))
        yr_cnt[ma["year"]] += 1
        obs_kept.append({
            "rfc": a, "title": ma["title"], "year": ma["year"], "date": ma["date"], "status": ma["status"],
            "obsoleted_by": b, "succ_title": mb["title"], "succ_year": mb["year"], "succ_date": mb["date"],
            "file": f"rfc{a}.txt", "succ_file": f"rfc{b}.txt",
        })

    cur_by_yr: dict[int, list] = {}
    for n, m in sorted(rfcs.items()):
        if n not in used and m["stream"] == "IETF" and not m["obsoleted_by"] and not m["updated_by"] and 1998 <= m["year"] <= 2022 and 8 <= m["pages"] <= 55:
            cur_by_yr.setdefault(m["year"], []).append((n, m))
    for y in cur_by_yr:
        cur_by_yr[y].sort(key=lambda x: C37.sha_bytes(f"v310-rfc-cur|{x[0]}"))
    cur_kept = []
    for yr, cnt in sorted(yr_cnt.items()):
        got = 0
        for n, m in cur_by_yr.get(yr, []) + cur_by_yr.get(yr - 1, []) + cur_by_yr.get(yr + 1, []):
            if got >= cnt:
                break
            if n in used:
                continue
            t = fetch_txt(n)
            if not (t and 6000 <= len(t) <= 150000):
                continue
            used.add(n)
            cur_kept.append({"rfc": n, "title": m["title"], "year": m["year"], "date": m["date"], "status": m["status"], "file": f"rfc{n}.txt"})
            got += 1

    upd_cands = [
        (n, m["updated_by"][0], m, rfcs[m["updated_by"][0]])
        for n, m in sorted(rfcs.items())
        if n not in used and m["stream"] == "IETF" and not m["obsoleted_by"] and 1998 <= m["year"] <= 2022 and 8 <= m["pages"] <= 55
        and len(m["updated_by"]) == 1 and m["updated_by"][0] in rfcs and m["updated_by"][0] not in used
        and rfcs[m["updated_by"][0]]["stream"] == "IETF" and rfcs[m["updated_by"][0]]["pages"] <= 65
        and not rfcs[m["updated_by"][0]]["obsoleted_by"]
    ]
    upd_cands.sort(key=lambda x: C37.sha_bytes(f"v310-rfc-upd|{x[0]}"))
    upd_kept = []
    for a, b, ma, mb in upd_cands:
        if len(upd_kept) >= 24:
            break
        if a in used or b in used:
            continue
        ta, tb = fetch_txt(a), fetch_txt(b)
        if not (ta and tb and 6000 <= len(ta) <= 150000 and 6000 <= len(tb) <= 150000 and str(a) in tb[:3000]):
            continue
        used.update((a, b))
        upd_kept.append({
            "rfc": a, "title": ma["title"], "year": ma["year"], "date": ma["date"], "status": ma["status"],
            "updated_by": b, "upd_title": mb["title"], "upd_year": mb["year"], "upd_date": mb["date"],
            "file": f"rfc{a}.txt", "upd_file": f"rfc{b}.txt",
        })

    manifest = {"split": "v3.10-heldout-prod", "corpus": "rfc", "obsoleted": obs_kept, "current": cur_kept, "updated": upd_kept}
    (here / "manifest_v310_heldout.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"[rfc-v310] DONE: obs={len(obs_kept)}, cur={len(cur_kept)}, upd={len(upd_kept)}", flush=True)


def fetch_pubmed() -> None:
    here = V3 / "corpus4-pubmed" / "v310_heldout"
    raw_dir = here / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    excl = load_excl()["pmcs"]
    used = set(excl)
    print(f"[pubmed-v310] excluding {len(excl)} v32..v39 PMCIDs", flush=True)

    eu = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    last = [0.0]

    def get(url: str, save_as: str | None = None) -> tuple[int, bytes]:
        if save_as and (raw_dir / save_as).exists():
            return 200, (raw_dir / save_as).read_bytes()
        for att in range(3):
            w = 0.5 - (time.time() - last[0])
            if w > 0:
                time.sleep(w)
            last[0] = time.time()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=90) as r:
                    st, b = r.status, r.read()
            except urllib.error.HTTPError as e:
                st, b = e.code, e.read()
            except Exception as e:
                st, b = 0, str(e).encode()
            h = J.sha(b)
            fn = save_as or f"search-{h[:16]}.xml"
            if st == 200:
                (raw_dir / fn).write_bytes(b)
            with (here / "requests.jsonl").open("a", encoding="utf-8", newline="\n") as lf:
                lf.write(json.dumps({"url": url, "status": st, "sha256": h, "bytes": len(b), "file": fn if st == 200 else None}) + "\n")
            if st == 200:
                return st, b
            if st in (429, 500, 502, 503, 504, 0) and att < 2:
                time.sleep(3 * (att + 1))
        return st, b

    def esearch(term: str, retmax: int = 1500) -> list[str]:
        st, b = get(eu + "esearch.fcgi?" + urllib.parse.urlencode({"db": "pmc", "term": term, "retmax": str(retmax)}))
        return ["PMC" + e.text for e in ET.fromstring(b).iter("Id") if e.text and e.text.isdigit()] if st == 200 else []

    def efetch(pid: str) -> bytes | None:
        st, b = get(eu + "efetch.fcgi?" + urllib.parse.urlencode({"db": "pmc", "id": pid, "retmode": "xml"}), save_as=f"{pid}.xml")
        return b if st == 200 else None

    def extract_journal(b: bytes) -> str:
        try:
            jt = ET.fromstring(b).find(".//journal-title")
            return " ".join("".join(jt.itertext()).split()) if jt is not None else ""
        except Exception:
            return ""

    def fmt_pd(pd: dict | None) -> tuple[int, str]:
        if not isinstance(pd, dict) or not pd.get("y"):
            return 0, ""
        return int(pd["y"]), f"{int(pd['y']):04d}-{int(pd.get('m') or 1):02d}-{int(pd.get('d') or 1):02d}"

    def clean_title(t: str) -> str:
        return re.sub(r"(?i)^retracted(?:\s+article)?\s*[:—–-]\s*", "", (t or "").strip()).strip()

    def named_secs_ok(doc: dict | None, jname: str) -> bool:
        if not doc or not doc.get("license_ok") or not doc.get("title") or not jname:
            return False
        yr, _ = fmt_pd(doc.get("pubdate"))
        if not (2015 <= yr <= 2025):
            return False
        units = doc.get("units") or []
        bad_secs = {"body", "abstract", "references", "acknowledgments", "funding", "supplementary", ""}
        real_secs = {str(u.get("sec") or "").strip() for u in units if str(u.get("sec") or "").strip().lower() not in bad_secs}
        tot = sum(len(u.get("text", "")) for u in units)
        return len(real_secs) >= 2 and 4500 <= tot <= 140000

    nids = [x for x in esearch('"cc by license"[filter] AND articletyperetraction AND 2016/01/01:2026/10/31[pdat]', retmax=1800) if x not in used]
    nids.sort(key=lambda x: C37.sha_bytes(f"v310-pm-n|{x}"))
    retracted = []
    for nid in nids:
        if len(retracted) >= 24:
            break
        if nid in used:
            continue
        try:
            nb = efetch(nid)
            nd = J.parse_article(nb) if nb else None
        except Exception:
            continue
        if not nd or not nd.get("license_ok") or nd.get("article_type") != "retraction":
            continue
        rels = [r for r in (nd.get("related") or []) if r.get("type") == "retracted-article"]
        if len(rels) != 1:
            continue
        rel = rels[0]
        t, i = (rel.get("id_type") or "").lower(), str(rel.get("id") or "").strip()
        oid = None
        if t in ("pmc", "pmcid") or i.upper().startswith("PMC"):
            d = "".join(ch for ch in i if ch.isdigit())
            oid = f"PMC{d}" if d else None
        elif t in ("pubmed", "pmid"):
            d = "".join(ch for ch in i if ch.isdigit())
            rids = esearch(f"{d}[pmid]", retmax=5) if d else []
            oid = rids[0] if len(rids) == 1 else None
        elif t == "doi" or i.startswith("10."):
            rids = esearch(f'"{i}"[doi]', retmax=5)
            oid = rids[0] if len(rids) == 1 else None
        if not oid or oid in used or oid == nid:
            continue
        try:
            ob = efetch(oid)
            od = J.parse_article(ob) if ob else None
        except Exception:
            continue
        oj = extract_journal(ob)
        if not named_secs_ok(od, oj):
            continue
        yr, pdate = fmt_pd(od.get("pubdate"))
        _, ndate = fmt_pd(nd.get("pubdate"))
        used.update((nid, oid))
        retracted.append({
            "orig_pmcid": oid, "notice_pmcid": nid, "title": clean_title(od["title"]), "journal": oj, "pub_date": pdate,
            "year": yr, "notice_title": nd["title"], "notice_date": ndate,
            "license_orig": (od.get("license_urls") or ["CC-BY"])[0], "license_notice": (nd.get("license_urls") or ["CC-BY"])[0],
        })

    need_years = Counter(x["year"] for x in retracted)
    retr_journals = sorted({x["journal"] for x in retracted})
    controls, j_ctrl = [], Counter()
    for yr, cnt in sorted(need_years.items()):
        got = 0
        cands = []
        for jn in retr_journals:
            if j_ctrl[jn] >= 2 or len(cands) >= cnt * 6:
                continue
            cands.extend([x for x in esearch(f'"cc by license"[filter] AND "{jn}"[journal] NOT articletyperetraction NOT "retracted publication"[pt] AND {yr}[dp]', retmax=6) if x not in used and x not in cands])
        cands.extend([x for x in esearch(f'"cc by license"[filter] AND "research-article"[filter] NOT articletyperetraction AND {yr}/01/01:{yr}/12/31[pdat]', retmax=200) if x not in used and x not in cands])
        for cid in cands:
            if got >= cnt:
                break
            if cid in used:
                continue
            try:
                cb = efetch(cid)
                cd = J.parse_article(cb) if cb else None
            except Exception:
                continue
            cj = extract_journal(cb)
            if j_ctrl[cj] >= 2 or not named_secs_ok(cd, cj):
                continue
            if cd.get("article_type") == "retraction" or any("retract" in str(r.get("type", "")).lower() for r in (cd.get("related") or [])):
                continue
            cyr, cpdate = fmt_pd(cd.get("pubdate"))
            if cyr != yr:
                continue
            used.add(cid)
            j_ctrl[cj] += 1
            controls.append({"pmcid": cid, "title": cd["title"], "journal": cj, "pub_date": cpdate, "year": yr,
                             "license": (cd.get("license_urls") or ["CC-BY"])[0]})
            got += 1

    manifest = {"split": "v3.10-heldout-prod", "corpus": "pubmed", "retracted": retracted, "controls": controls}
    (here / "manifest_v310_heldout.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"[pubmed-v310] DONE: retracted={len(retracted)}, controls={len(controls)}", flush=True)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "eurlex"):
        fetch_eurlex()
    if what in ("all", "rfc"):
        fetch_rfc()
    if what in ("all", "pubmed"):
        fetch_pubmed()
