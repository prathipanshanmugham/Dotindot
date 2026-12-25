"""The languages the assistant in the client login speaks, and how it tells which one it is being asked in.

One file per language in languages/ — plain text, so a native speaker can correct a sentence without touching any code:
  words   what the assistant and its screen say (every language has the same list; {name}, {date} … are filled in). a_… are answers, wa_… is for WhatsApp
  months  for dates like "10 டிசம்பர் 2026"
  say     how people write about each subject in the language's own letters, as beginnings of words ("=" in front: the whole word only,
          "~" behind a subject: only a hint). Indian languages add endings to a word, so "பில்" also finds "பில்லை" and "பில்லுக்கு"
  typed   the same language typed in English letters ("evlo kattanum", "kitna dena hai"): marks give the language away
  marks   words that tell two languages with the same letters apart (Hindi and Marathi, Bengali and Assamese)

With an AI provider connected the AI understands any language by itself; this is for its screen, for the answers that need no AI,
and for noting which language a client uses.
"""
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

FOLDER = Path(__file__).resolve().parent / "languages"
ORDER = ["en", "hi", "ta", "te", "kn", "ml", "mr", "bn", "gu", "pa", "or", "as", "ur"]
LANGS: Dict[str, dict] = {c: json.loads((FOLDER / f"{c}.json").read_text(encoding="utf-8")) for c in ORDER}
RIGHT_TO_LEFT = {"ur", "ar", "fa", "he", "ks", "sd"}

SCRIPTS = {"Devanagari": [(0x0900, 0x097F), (0xA8E0, 0xA8FF)], "Bengali": [(0x0980, 0x09FF)], "Gurmukhi": [(0x0A00, 0x0A7F)], "Gujarati": [(0x0A80, 0x0AFF)],
           "Odia": [(0x0B00, 0x0B7F)], "Tamil": [(0x0B80, 0x0BFF)], "Telugu": [(0x0C00, 0x0C7F)], "Kannada": [(0x0C80, 0x0CFF)], "Malayalam": [(0x0D00, 0x0D7F)],
           "Arabic": [(0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFC)]}
URDU = set("ٹڈڑںےگچپھہیک")                                                   # letters Urdu has and Arabic doesn't
BY_SCRIPT: Dict[str, List[str]] = {}
for _c, _l in LANGS.items():
    BY_SCRIPT.setdefault(_l["script"], []).append(_c)

# ------------------------------------------------------------------ the same word written in different ways counts as one
# joiners between letters, the dot under a letter (ज़ / ज), and the marks above Arabic letters
_DROP = {**dict.fromkeys([0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD, 0x093C, 0x09BC, 0x0A3C, 0x0ABC, 0x0B3C, 0x0CBC, 0x0670, 0x0640], None),
         **dict.fromkeys(range(0x064B, 0x0653), None), ord("'"): None, 0x2019: None, 0x2018: None, 0x02BC: None}
_SAME = str.maketrans({"ൺ": "ണ്", "ൻ": "ന്", "ർ": "ര്", "ൽ": "ല്", "ൾ": "ള്", "ൿ": "ക്", "ي": "ی", "ى": "ی", "ك": "ک", "ه": "ہ", "ة": "ہ"})
_STOPS = "\u094D\u09CD\u0A4D\u0ACD\u0B4D\u0BCD\u0C4D\u0CCD\u0D4D"          # the sign that a letter has no vowel: gone once an ending follows


def norm(text: str) -> str:
    """Small letters, one way of writing each letter, no punctuation: what is compared."""
    s = unicodedata.normalize("NFC", str(text or "")).translate(_SAME).translate(_DROP).casefold()
    s = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s).replace("്്", "്")
    return " ".join(s.split())


class Stem(NamedTuple):
    text: str
    whole: bool
    weight: float


def _stems(entries: Dict[str, list]) -> Dict[str, List[Stem]]:
    out: Dict[str, List[Stem]] = {}
    for subject, listed in (entries or {}).items():
        if subject == "marks":
            continue
        for w in listed:
            whole, t = w.startswith("="), norm(w.lstrip("="))
            t = t if whole else t.rstrip(_STOPS)
            out.setdefault(subject.rstrip("~"), []).append(Stem(t, whole, 0.4 if subject.endswith("~") else 1.0))
    return out


SAY = {c: _stems(d.get("say")) for c, d in LANGS.items()}
TYPED = {c: _stems(d.get("typed")) for c, d in LANGS.items()}
MARKS = {c: {norm(w) for w in d.get("marks") or []} for c, d in LANGS.items()}
TYPED_MARKS = {c: {norm(w) for w in d["typed"]["marks"]} for c, d in LANGS.items()}
TELLING = {c: [s for stems in TYPED[c].values() for s in stems if s.weight == 1 and len(s.text) > 4] for c in ORDER[1:]}      # "maathanum" says Tamil as well as "enna" does


def _has(text: str, stem: Stem) -> bool:
    return f" {stem.text} " in text if stem.whole else f" {stem.text}" in text


# ------------------------------------------------------------------ which language is this?
def _letters(text: str) -> Dict[str, int]:
    found: Dict[str, int] = {}
    for ch in text:
        if unicodedata.category(ch)[0] != "L":
            continue
        n = ord(ch)
        script = next((s for s, spans in SCRIPTS.items() if any(a <= n <= b for a, b in spans)), "Latin" if n < 0x250 else "Other")
        found[script] = found.get(script, 0) + 1
    return found


def _names(text: str) -> set:
    """The words of a name ("Ami Jewellers project"): they say nothing about the language. Not when every word starts with a capital."""
    words = [w for w in re.findall(r"[^\W\d_]+", text) if len(w) == 1 or not w.isupper()]
    big = [w[0].isupper() for w in words]
    return set() if all(big) else {norm(w) for i, w in enumerate(words) if big[i] and (big[i + 1:i + 2] == [True] or (i and big[i - 1]))}


class Heard(NamedTuple):
    code: str
    typed: bool          # an Indian language typed in English letters


def detect(text: str, last: str = "", home: str = "") -> Optional[Heard]:
    """The language of a message, or None when it doesn't give itself away ("ok", "INV/26-27/0005"): then the conversation stays in the one it has.
    last: the conversation's language so far, home: the client's own region. They decide between languages that look alike."""
    letters = _letters(text)
    if not letters:
        return None
    own = {s: n for s, n in letters.items() if s not in ("Latin", "Other")}
    if own:
        script = max(own, key=own.get)
        if script == "Arabic" and not set(text) & URDU:
            return None                                                     # Arabic: no words here either, the AI sees to it
        if own[script] >= 2 and own[script] * 5 >= sum(letters.values()):     # "என் invoice status" is Tamil
            return Heard(_among(BY_SCRIPT[script], norm(text), last, home), False)
    if letters.get("Other", 0) > letters.get("Latin", 0):
        return None                                                         # a language without its own words here: the AI sees to it
    names = _names(text)
    words = [w for w in norm(text).split() if w not in names]
    english = sum(1 for w in words if w in TYPED_MARKS["en"])
    points, line = {}, f" {' '.join(words)} "
    for c in ORDER[1:]:
        hits = {w for w in words if w in TYPED_MARKS[c]}
        more = [s for s in TELLING[c] if _has(line, s) and not any(w.startswith(s.text.split()[0]) for w in hits)]
        points[c] = sum(2 if sum(w in TYPED_MARKS[o] for o in ORDER[1:]) == 1 else 1 for w in hits) + max((1.5 + len(s.text) / 100 for s in more), default=0)
    best = max(points.values())
    if best > english:
        top = [c for c in ORDER[1:] if points[c] == best]
        return Heard(next((c for c in (last, home) if c in top), top[0]), True)
    return Heard("en", False) if english or sum(1 for w in words if w.isalpha()) > 3 else None


def _among(codes: List[str], text: str, last: str, home: str) -> str:
    """Two languages, one alphabet: the words decide, then the conversation, then the region."""
    if len(codes) == 1:
        return codes[0]
    if "ৰ" in text or "ৱ" in text:                                           # letters only Assamese has
        return "as"
    words = text.split()
    points = {c: sum(1 for w in words if w in MARKS[c]) for c in codes}
    top = [c for c in codes if points[c] == max(points.values())]
    return next((c for c in (last, home) if c in top), top[0])


def of_place(state: str) -> str:
    """The language of an Indian state, "" when it has none here."""
    state = " ".join(str(state or "").lower().split())
    return next((c for c in ORDER if state and state in LANGS[c]["states"]), "")


def of_browser(tag: str) -> str:
    """"ta-IN" → "ta"."""
    code = str(tag or "").lower().replace("_", "-").split("-")[0]
    return code if code in LANGS else ""


def listing(home: str = "") -> List[dict]:
    """The languages to choose from: English, then the client's own region's, then the others."""
    order = [c for c in ("en", home) if c in LANGS] + [c for c in ORDER if c not in ("en", home)]
    return [{k: LANGS[c][k] for k in ("code", "name", "native", "dir", "speech")} for c in order]


# ------------------------------------------------------------------ what is it about?
WANTS = {"person", "request", "team"}                                      # said in a phrase ("isn't working", "call me", "who looks after"), the others with a noun
FIRST = ["person", "request", "quote", "ticket", "agreement", "results", "pay", "report", "team", "project"]      # who wins when two fit equally well


def subject(text: str, code: str = "en", but: tuple = ()) -> str:
    """person (wants to talk to us), request (something to change or to repair), pay, quote, project, results, ticket, team, agreement, report,
    hello, thanks, or "" when none fits."""
    t = f" {norm(text)} "
    lists = [SAY["en"], TYPED.get(code) or {}] + [SAY[c] for s in _letters(text) if s in SCRIPTS for c in BY_SCRIPT[s]]
    said: Dict[str, List[Stem]] = {}
    for stems in lists:
        for name, options in stems.items():
            said.setdefault(name, []).extend(s for s in options if _has(t, s))
    # A phrase outweighs a word: "the form on the website isn't working" is about what is broken. Two words don't outweigh one: "the invoice for the website
    # project" is about a bill. And the "how many" in "how many days", or the "work" in "isn't working", belongs to that phrase and hints at nothing else.
    points: Dict[str, float] = {}
    for name, stems in said.items():
        clear = [len(s.text.split()) for s in stems if s.weight == 1]
        hint = any(s.weight < 1 and not any(s.text in o.text and len(s.text) < len(o.text) for other, more in said.items() if other != name for o in more) for s in stems)
        if clear or hint:
            points[name] = min(2 if name in WANTS else 1, max(clear, default=0)) + 0.4 * hint
    found = {k: v for k, v in points.items() if k in FIRST and k not in but}
    if found:
        best = max(found.values())
        return next(k for k in FIRST if found.get(k) == best)
    return next((k for k in ("thanks", "hello") if points.get(k)), "")


def last_month(text: str) -> bool:
    t = f" {norm(text)} "
    return any(_has(t, s) for c in ORDER for s in (SAY[c].get("last_month") or []) + (TYPED[c].get("last_month") or []))


# ------------------------------------------------------------------ saying it
def say(code: str, key: str, **fill) -> str:
    text = (LANGS.get(code) or LANGS["en"])["words"][key]
    for k, v in fill.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def words_of(code: str, name: str, first: str) -> Dict[str, str]:
    """Everything the assistant's screen shows in this language, with its name and the client's first name filled in."""
    return {k: v.replace("{name}", name).replace("{first}", first) for k, v in (LANGS.get(code) or LANGS["en"])["words"].items() if not k.startswith(("a_", "wa_"))}


def day(code: str, iso) -> str:
    try:
        d = date.fromisoformat(str(iso or "")[:10])
    except ValueError:
        return ""
    return f"{d.day} {(LANGS.get(code) or LANGS['en'])['months'][d.month - 1]} {d.year}"


def direction(code: str) -> str:
    return "rtl" if code in RIGHT_TO_LEFT else "ltr"
