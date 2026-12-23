# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Download the original source documents of a NowThen corpus, rebuild it, and verify it byte for byte.

For each corpus the script

1. downloads, from the original public source, every raw document the frozen builder needs
   (URLs and SHA-256 digests are recorded in <corpus>/v310_heldout/requests.jsonl) into
   <corpus>/v310_heldout/raw/ (git-ignored), checking every digest;
2. runs the frozen builder (build_v310_heldout.py) into a temporary directory;
3. compares every file of that build with the digests in provenance/v3.10/FREEZE-V310-HELDOUT.sha256;
4. copies the document texts that are missing from the repository build (the IETF RFC texts, which
   are not redistributed in git) into <corpus>/v310_heldout/build/corpus/.

Usage:
  python scripts/fetch_sources.py rfc            # required once before evaluating on the rfc corpus
  python scripts/fetch_sources.py eurlex pubmed  # optional: independently rebuild the shipped corpora
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nowthen_common as NC  # noqa: E402

ROOT = NC.ROOT
UA = "NowThen-benchmark/1.0 (research; public-data benchmark; https://github.com/crow-hq/nowthen)"
FREEZE = ROOT / "provenance" / "v3.10" / "FREEZE-V310-HELDOUT.sha256"
EXTRA_HEADERS = {"eurlex": {"Accept": "application/xhtml+xml, text/html", "Accept-Language": "eng"}}


def needed_files(corpus: str, manifest: dict) -> list[str]:
    if corpus == "eurlex":
        return [x["file"] for k in ("repealed", "in_force", "amended") for x in manifest[k]]
    if corpus == "rfc":
        out = [x["file"] for k in ("obsoleted", "current", "updated") for x in manifest[k]]
        out += [x["succ_file"] for x in manifest["obsoleted"]] + [x["upd_file"] for x in manifest["updated"]]
        return out
    ids = [x["orig_pmcid"] for x in manifest["retracted"]] + [x["notice_pmcid"] for x in manifest["retracted"]]
    ids += [x["pmcid"] for x in manifest["controls"]]
    return [f"{i}.xml" for i in ids]


def download(url: str, headers: dict, retries: int = 3) -> bytes:
    h = {"User-Agent": UA, **headers}
    last = None
    for k in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            time.sleep(3 * (k + 1))
    raise RuntimeError(f"{url}: {last}")


def fetch(corpus: str, delay: float) -> Path:
    vdir = NC.BUILDS[corpus].parent
    raw = vdir / "raw"
    raw.mkdir(exist_ok=True)
    manifest = json.loads((vdir / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
    reqs = {r["file"]: r for r in NC.read_jsonl(vdir / "requests.jsonl") if r.get("file")}
    files = sorted(set(needed_files(corpus, manifest)))
    bad = []
    for i, fn in enumerate(files, 1):
        rec = reqs[fn]
        dest = raw / fn
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == rec["sha256"]:
            continue
        time.sleep(delay)
        body = download(rec["url"], EXTRA_HEADERS.get(corpus, {}))
        dest.write_bytes(body)
        if hashlib.sha256(body).hexdigest() != rec["sha256"]:
            bad.append(fn)
        if i % 25 == 0 or i == len(files):
            print(f"[{corpus}] {i}/{len(files)} source files", flush=True)
    if bad:
        print(f"[{corpus}] WARNING: {len(bad)} source files differ from the recorded digest "
              f"(the publisher changed them since the freeze): {bad[:5]}", flush=True)
    return raw


def frozen_digests(corpus: str) -> dict[str, str]:
    prefix = NC.BUILDS[corpus].relative_to(ROOT).as_posix() + "/"
    out = {}
    for line in FREEZE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            h, rel = line.split(None, 1)
            if rel.startswith(prefix):
                out[rel[len(prefix):]] = h
    return out


def rebuild_and_verify(corpus: str) -> None:
    import build_v310_heldout as B  # frozen builder; imported late because it imports the corpus helpers

    build_fn = {"eurlex": B.build_eurlex, "rfc": B.build_rfc, "pubmed": B.build_pubmed}[corpus]
    expected = frozen_digests(corpus)
    tmp = Path(tempfile.mkdtemp(prefix=f"nowthen_{corpus}_"))
    try:
        build_fn(tmp)
        got = {p.relative_to(tmp).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in sorted(tmp.rglob("*")) if p.is_file()}
        missing = sorted(set(expected) - set(got))
        extra = sorted(set(got) - set(expected))
        differ = sorted(k for k in set(got) & set(expected) if got[k] != expected[k])
        if missing or extra or differ:
            raise SystemExit(f"[{corpus}] rebuild does NOT match the frozen release: "
                             f"missing={missing[:5]} extra={extra[:5]} differ={differ[:5]}")
        print(f"[{corpus}] rebuild matches the frozen release: {len(got)} files, all SHA-256 identical", flush=True)
        dest_root = NC.BUILDS[corpus]
        copied = 0
        for rel in got:
            dest = dest_root / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tmp / rel, dest)
                copied += 1
        if copied:
            print(f"[{corpus}] installed {copied} document texts into {dest_root.relative_to(ROOT).as_posix()}/", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("corpora", nargs="+", choices=NC.CORPORA)
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between requests (be polite to the publishers)")
    a = ap.parse_args()
    for corpus in a.corpora:
        fetch(corpus, a.delay)
        rebuild_and_verify(corpus)


if __name__ == "__main__":
    main()
