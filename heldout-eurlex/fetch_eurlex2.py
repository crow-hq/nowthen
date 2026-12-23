# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch the consolidated versions of the EU acts of acts.json, in English and Italian, from the public Cellar endpoints of EUR-Lex.

Usage: python -I fetch_eurlex.py [--acts acts.json] [--out raw] [--manifest manifest.json] [--cutoff 2025-07-01] [--until YYYY-MM-DD]
                                 [--only CELEX,CELEX] [--tiers primary,repealed] [--max-post 2] [--max-amending 8] [--sleep 1.0] [--dry-run]

What it does, act by act:
  1. SPARQL on Cellar: the consolidated versions (CELEX 0YYYYTNNNN-YYYYMMDD), the acts that amend the act, the act that repeals it, the
     EuroVoc descriptors (best effort: a failure is recorded in the manifest, not fatal).
  2. Keeps the last version dated before the cutoff (t0) and the post-cutoff versions (the first and the last when --max-post is 2).
  3. Downloads each kept version, and the text of each amending act, in the two languages (GET on the Cellar resource URL with the Accept
     and Accept-Language headers), into the raw/ cache with the sha256 of every file; a file already in the cache with the same hash is not
     downloaded again.
  4. Writes manifest.json: the input of build_eurlex.py.

Licence of what is downloaded: EUR-Lex content is reusable under CC BY 4.0 (Commission Decision 2011/833/EU), with attribution to the
European Union. Consolidated texts are a documentation tool and have no legal effect; only the texts of the Official Journal are
authentic. The raw cache is not part of the repository: keep the link and the checksums, not the texts.

The eur-lex.europa.eu HTML pages answer scripted clients with a challenge page, so this script uses the Cellar URLs only. It is polite:
one request at a time, a pause between requests, a generic User-Agent, no personal data. Standard library only.
"""
__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
RESOURCE = "https://publications.europa.eu/resource/celex/"
UA = "research-fetch/0.1 (public-data benchmark; no personal data)"
LANG3 = {"en": "eng", "it": "ita"}
PREFIX = "PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>\nPREFIX skos: <http://www.w3.org/2004/02/skos/core#>\n"
CELEX_RE = re.compile(r"^\d\d{4}[A-Z]\d{4}$")
LICENCE = {"reuse": "CC BY 4.0, Commission Decision 2011/833/EU", "attribution": "(c) European Union, https://eur-lex.europa.eu/",
           "legal_value": "consolidated texts have no legal effect; only the Official Journal texts are authentic"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def http(url, data=None, headers=None, timeout=120, retries=3):
    """the body of the URL (redirects followed, the headers kept); retries with a growing pause on a transient error"""
    h = {"User-Agent": UA}
    h.update(headers or {})
    last = None
    for k in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 404):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
        time.sleep(3 * (k + 1))
    raise RuntimeError(f"{url}: {last}")


def sparql(query, timeout=180):
    body = urllib.parse.urlencode({"query": PREFIX + query}).encode()
    raw = http(SPARQL, data=body, headers={"Accept": "application/sparql-results+json", "Content-Type": "application/x-www-form-urlencoded"}, timeout=timeout)
    return [{k: v["value"] for k, v in b.items()} for b in json.loads(raw)["results"]["bindings"]]


def work_filter(celex):
    return f'?w cdm:resource_legal_id_celex ?bs . FILTER(STR(?bs)="{celex}")'


def list_versions(celex):
    """the consolidated versions of an act: [(YYYY-MM-DD, consolidated CELEX)]"""
    cons = "0" + celex[1:]
    rows = sparql(f'SELECT DISTINCT ?c WHERE {{ ?w cdm:resource_legal_id_celex ?c . FILTER(STRSTARTS(STR(?c),"{cons}-")) }} ORDER BY ?c')
    out = []
    for r in rows:
        m = re.fullmatch(re.escape(cons) + r"-(\d{4})(\d\d)(\d\d)", r["c"])
        if m:
            out.append((f"{m.group(1)}-{m.group(2)}-{m.group(3)}", r["c"]))
    return sorted(set(out))


def list_amending(celex):
    rows = sparql(f'SELECT DISTINCT ?ac ?d WHERE {{ {work_filter(celex)} ?a cdm:resource_legal_amends_resource_legal ?w . '
                  f'?a cdm:resource_legal_id_celex ?ac . FILTER(STRSTARTS(STR(?ac),"3")) OPTIONAL {{ ?a cdm:work_date_document ?d }} }} ORDER BY ?d ?ac')
    return sorted({(r.get("d", ""), r["ac"]) for r in rows})


def list_repealed_by(celex):
    rows = sparql(f'SELECT DISTINCT ?ac ?d WHERE {{ {work_filter(celex)} ?a cdm:resource_legal_repeals_resource_legal ?w . '
                  f'?a cdm:resource_legal_id_celex ?ac . FILTER(STRSTARTS(STR(?ac),"3")) OPTIONAL {{ ?a cdm:work_date_document ?d }} }} ORDER BY ?d ?ac')
    return sorted({(r.get("d", ""), r["ac"]) for r in rows})


def list_eurovoc(celex):
    rows = sparql(f'SELECT DISTINCT ?c ?le ?li WHERE {{ {work_filter(celex)} ?w cdm:work_is_about_concept_eurovoc ?c . '
                  f'OPTIONAL {{ ?c skos:prefLabel ?le . FILTER(LANG(?le)="en") }} OPTIONAL {{ ?c skos:prefLabel ?li . FILTER(LANG(?li)="it") }} }} ORDER BY ?c', timeout=150)
    out = {}
    for r in rows:
        e = out.setdefault(r["c"], {"id": r["c"].rsplit("/", 1)[-1], "en": None, "it": None})
        e["en"] = e["en"] or r.get("le")
        e["it"] = e["it"] or r.get("li")
    return [out[k] for k in sorted(out)]


def choose_versions(versions, cutoff, until, max_post):
    """t0 = the last version dated before the cutoff; post = the versions from the cutoff to --until (the first and the last when max_post is 2)"""
    before = [v for v in versions if v[0] < cutoff]
    post = [v for v in versions if cutoff <= v[0] <= until]
    if max_post and len(post) > max_post:
        post = post[: max_post - 1] + post[-1:]
    return ([("t0",) + before[-1]] if before else []) + [("post",) + v for v in post]


def download(celex, lang, dest, known_sha, sleep):
    """the XHTML of a CELEX resource in a language into dest; returns {path, sha256, bytes, url}"""
    url = RESOURCE + celex
    if os.path.exists(dest):
        b = open(dest, "rb").read()
        if known_sha is None or sha256_bytes(b) == known_sha:
            return {"path": dest, "sha256": sha256_bytes(b), "bytes": len(b), "url": url, "cached": True}
    time.sleep(sleep)
    b = http(url, headers={"Accept": "application/xhtml+xml", "Accept-Language": LANG3[lang]}, timeout=180)
    if len(b) < 1000 or b.lstrip()[:5] not in (b"<?xml", b"<html", b"<!DOC"):
        rej = os.path.join(os.path.dirname(os.path.dirname(dest)), "rejected", os.path.basename(dest))
        os.makedirs(os.path.dirname(rej), exist_ok=True)
        with open(rej, "wb") as f:
            f.write(b)
        raise RuntimeError(f"{celex} {lang}: not an XHTML document ({len(b)} bytes)")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "wb") as f:
        f.write(b)
    return {"path": dest, "sha256": sha256_bytes(b), "bytes": len(b), "url": url, "cached": False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--acts", default=os.path.join(HERE, "acts.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "raw"))
    ap.add_argument("--manifest", default=os.path.join(HERE, "manifest.json"))
    ap.add_argument("--cutoff", default="2025-07-01", help="first date of a change that can enter the gold (the reader's cutoff plus one day)")
    ap.add_argument("--until", default=datetime.date.today().isoformat(), help="no consolidated version dated after this day")
    ap.add_argument("--only", default="")
    ap.add_argument("--tiers", default="primary,repealed")
    ap.add_argument("--max-post", type=int, default=2)
    ap.add_argument("--max-amending", type=int, default=8)
    ap.add_argument("--langs", default="en,it")
    ap.add_argument("--sleep", type=float, default=1.0)
    ap.add_argument("--no-eurovoc", action="store_true")
    ap.add_argument("--no-amending-text", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="run the SPARQL lookups and print the plan; download nothing")
    a = ap.parse_args()
    acts = json.load(open(a.acts, encoding="utf-8"))["acts"]
    tiers = set(a.tiers.split(","))
    only = {x for x in a.only.split(",") if x}
    langs = [x for x in a.langs.split(",") if x]
    old = json.load(open(a.manifest, encoding="utf-8")) if os.path.exists(a.manifest) else {"acts": {}}
    man = {"schema": 1, "benchmark": "NowThen", "corpus": "eurlex", "cutoff": a.cutoff, "until": a.until, "licence": LICENCE, "acts": {}}
    for act in acts:
        c = act["celex"]
        if (only and c not in only) or act["tier"] not in tiers or not CELEX_RE.match(c):
            continue
        prev = old.get("acts", {}).get(c, {})
        log(f"== {c} {act['short_en']}")
        entry = {"celex": c, "tier": act["tier"], "versions": [], "amending": [], "repealed_by": None, "eurovoc": [], "errors": []}
        try:
            vers = choose_versions(list_versions(c), a.cutoff, a.until, a.max_post)
        except RuntimeError as e:
            entry["errors"].append(str(e))
            vers = []
        try:
            rb = list_repealed_by(c)
            entry["repealed_by"] = {"date": rb[0][0], "celex": rb[0][1]} if rb else None
        except RuntimeError as e:
            entry["errors"].append(str(e))
        if not a.no_eurovoc:
            try:
                entry["eurovoc"] = list_eurovoc(c)
            except RuntimeError as e:
                entry["errors"].append("eurovoc: " + str(e))
        amend = []
        if vers:
            try:
                lo = vers[0][1] if vers[0][0] == "t0" else a.cutoff
                amend = [x for x in list_amending(c) if x[0] and lo <= x[0] <= a.until][: a.max_amending]
            except RuntimeError as e:
                entry["errors"].append(str(e))
        log("   versions:", [(v[0], v[1]) for v in vers], "amending:", [x[1] for x in amend])
        for role, date, cons in vers:
            ent = {"role": role, "date": date, "cons_celex": cons, "files": {}}
            for lg in langs:
                dest = os.path.join(a.out, "cellar", f"{cons}.{LANG3[lg]}.xhtml")
                known = next((f["files"].get(lg, {}).get("sha256") for f in prev.get("versions", []) if f["cons_celex"] == cons), None)
                if a.dry_run:
                    ent["files"][lg] = {"path": dest, "url": RESOURCE + cons}
                else:
                    try:
                        ent["files"][lg] = download(cons, lg, dest, known, a.sleep)
                    except RuntimeError as e:
                        entry["errors"].append(str(e))
            entry["versions"].append(ent)
        if not a.no_amending_text:
            for date, ac in amend:
                ent = {"celex": ac, "date": date, "files": {}}
                for lg in langs:
                    dest = os.path.join(a.out, "cellar", f"{ac}.{LANG3[lg]}.xhtml")
                    known = next((f["files"].get(lg, {}).get("sha256") for f in prev.get("amending", []) if f["celex"] == ac), None)
                    if a.dry_run:
                        ent["files"][lg] = {"path": dest, "url": RESOURCE + ac}
                    else:
                        try:
                            ent["files"][lg] = download(ac, lg, dest, known, a.sleep)
                        except RuntimeError as e:
                            entry["errors"].append(str(e))
                entry["amending"].append(ent)
        else:
            entry["amending"] = [{"celex": ac, "date": date, "files": {}} for date, ac in amend]
        man["acts"][c] = entry
    if a.dry_run:
        print(json.dumps(man, indent=1, ensure_ascii=False))
        return 0
    base = os.path.dirname(os.path.abspath(a.manifest))
    for e in man["acts"].values():
        for ent in e["versions"] + e["amending"]:
            for f in ent["files"].values():
                if "path" in f:
                    f["path"] = os.path.relpath(os.path.abspath(f["path"]), base).replace(os.sep, "/")
    tmp = a.manifest + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    os.replace(tmp, a.manifest)
    bad = sum(len(e["errors"]) for e in man["acts"].values())
    log(f"manifest: {a.manifest}, {len(man['acts'])} acts, {bad} errors")
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
