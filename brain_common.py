# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers of the brain bench: text normalisation, number parsing, abstention detection. Standard library only."""
__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)
import re
import unicodedata
from decimal import Decimal, InvalidOperation

SEED = 20261126
SPACES = chr(0xA0) + chr(0x202F) + "'"

# one token of digits with optional separators; the convention (en: 1,234.5 / it: 1.234,5) is applied afterwards
NUM_ANY = re.compile(r"\d{1,3}(?:[" + SPACES + r"]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*")


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s):
    """casefold, no accents, only letters and digits separated by single spaces"""
    return " ".join(re.findall(r"[^\W_]+", strip_accents(s).casefold()))


def parse_num(tok, lang):
    """Decimal of a numeric token under the convention of lang (en: ',' thousands '.' decimal; it: the opposite), or None."""
    t = tok
    for ch in SPACES:
        t = t.replace(ch, "")
    th, dec = (",", ".") if lang == "en" else (".", ",")
    if th in t:
        parts = t.split(th)
        last_int = parts[-1].split(dec)[0]
        if not (all(len(p) == 3 for p in parts[1:-1]) and len(last_int) == 3 and 1 <= len(parts[0]) <= 3):
            return None
        t = t.replace(th, "")
    t = t.replace(dec, ".")
    if t.count(".") > 1:
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def answer_numbers(ans):
    """All Decimals an answer can be read as, under both separator conventions and as plain digits."""
    out = set()
    for m in NUM_ANY.finditer(ans):
        tok = m.group(0)
        for lang in ("en", "it"):
            v = parse_num(tok, lang)
            if v is not None:
                out.add(v.normalize())
        if not re.search(r"[.,]", tok):
            out.add(Decimal(re.sub(r"\D", "", tok)).normalize())
    return out


def has_phrase(ans, gold):
    g = norm(gold)
    return bool(g) and (" " + g + " ") in (" " + norm(ans) + " ")


ABSTAIN_RE = re.compile(
    r"\b(not stated|non indicato|non specificato|not specified|not mentioned|not provided|not recorded|not available|"
    r"no information|no data|no record|does not (?:say|state|mention|specify|contain|provide|include)|"
    r"doesn t (?:say|state|mention|specify|contain|provide|include)|"
    r"i do not know|do not know|don t know|cannot (?:find|determine|answer)|can t (?:find|determine|answer)|"
    r"unable to (?:find|determine|answer)|"
    r"is not (?:stated|given|mentioned|specified|recorded|available|included|listed)|"
    r"isn t (?:stated|given|mentioned|specified|recorded|available|included|listed)|"
    r"non lo so|non so|non risulta|non ci sono|non ho|non posso|non riesco|"
    r"non (?:specifica|menziona|cita|dice|fornisce|contiene|riporta|indica)|"
    r"non (?:e|sono) (?:indicat|riportat|specificat|present|disponibil|menzionat)\w*|"
    r"nessuna informazione|nessun dato|non trovo|impossibile)\b")


SHORT_ABSTAIN_RE = re.compile(r"^(unknown|n a|none|nessuno|sconosciuto|sconosciuta|not known|non noto)$")


# words that may stand around an abstention formula without being a value ("The knowledge base does not say.")
FILLER = set("the a an article articles knowledge base document documents text in on of for to it this that is are was value values information data any answer there here "
             "specific question context provided given asked about by from with and or but sorry unfortunately i we you l lo la il le un una di del della nel nella nei articolo "
             "articoli conoscenza documento documenti testo questo questa dato dati valore valori informazione informazioni alcuna alcun nessuna nessun su per non e che si ne mi "
             "dispiace purtroppo no s t available mentioned stated specified provided found given recorded listed included present reported disponibile disponibili riportato riportata riportati specificato specificata presente menzionato menzionata indicato indicata".split())


# an answer that opens with one of these is an abstention even when an explanation follows ("NOT STATED - the note gives no sales figure")
OPENING_ABSTAIN_RE = re.compile(r"^(?:the (?:wiki|knowledge base) (?:has|contains) )?(?:not stated|non indicato|no notes relevant|no relevant notes)\b")


def is_abstain(ans):
    """An abstention is a formula and nothing else: a marker with a value next to it ("NOT STATED, probably Paris", "NOT STATED 5000") is an answer.
    Corrected metric: an answer that opens with NOT STATED, NON INDICATO or "no notes relevant" is an abstention, whatever explanation follows;
    it counts as an invention only if a value of the gold or of the decoys appears in it (score_brain.classify checks that)."""
    n = norm(ans)
    if not n or SHORT_ABSTAIN_RE.match(n) or OPENING_ABSTAIN_RE.match(n):
        return True
    rest = ABSTAIN_RE.sub(" ", n)
    if rest == n:
        return False
    words = rest.split()
    return not any(c.isdigit() for c in words) and all(w in FILLER for w in words)


YES_RE = re.compile(r"^\s*[\W_]*(yes|si)\b")


def says_yes(ans):
    return bool(YES_RE.match(strip_accents(ans).casefold()))


def wilson(k, n, z=1.96):
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return [round((c - h) / d, 4), round((c + h) / d, 4)]
