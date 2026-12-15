"""Offline proofreading engine.

Pure text-in / issues-out: no GUI, no file access, no network. Every issue
carries character offsets into the original text so the GUI can highlight it
and apply a fix exactly where it belongs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .spelling import US_TO_UK, SpellingService

# Categories (shown in the UI and the report)
SPELLING = "Spelling"
UK_SPELLING = "Spelling (UK style)"
REPEATED = "Repeated word"
CAPITALISATION = "Capitalisation"
PUNCTUATION = "Punctuation"
GRAMMAR = "Grammar"
CONSISTENCY = "Inconsistent spelling"
STYLE = "Style"

_UK_PAIR_FORMS = set(US_TO_UK.values())

_WORD_RE = re.compile(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)?")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+|[\w.+-]+@[\w-]+\.[\w.]+",
                     re.IGNORECASE)
_SENTENCE_END = ".!?"


@dataclass
class Issue:
    category: str
    start: int
    end: int
    message: str
    suggestion: str | None = None        # replacement for text[start:end]
    alternatives: list[str] = field(default_factory=list)
    safe: bool = False                    # safe for "apply all safe fixes"
    excerpt: str = ""                     # sentence containing the issue
    original: str = ""                    # text[start:end] at check time

    @property
    def signature(self) -> tuple[str, str, str]:
        """Stable identity used to remember dismissed issues after re-checks."""
        return (self.category, self.original.lower(), self.excerpt.lower())


@dataclass
class Stats:
    words: int = 0
    sentences: int = 0
    average_sentence_length: float = 0.0
    long_sentences: int = 0
    flesch_reading_ease: float = 0.0
    characters: int = 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def sentence_excerpt(text: str, start: int, end: int, limit: int = 180) -> str:
    lo = start
    while lo > 0 and text[lo - 1] not in _SENTENCE_END + "\n":
        lo -= 1
    hi = end
    while hi < len(text) and text[hi] not in _SENTENCE_END + "\n":
        hi += 1
    if hi < len(text) and text[hi] in _SENTENCE_END:
        hi += 1
    excerpt = " ".join(text[lo:hi].split())
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 1].rstrip() + "\u2026"
    return excerpt


def _match_case(original: str, replacement: str) -> str:
    if original[:1].isupper() and replacement:
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _is_sentence_start(text: str, pos: int) -> bool:
    i = pos - 1
    while i >= 0 and text[i] in " \t\"'\u201c\u2018(":
        i -= 1
    if i < 0:
        return True
    if text[i] == "\n":
        return True
    return text[i] in _SENTENCE_END


_ABBREVIATIONS = {
    "dr", "mr", "mrs", "ms", "st", "prof", "sr", "jr", "vs", "etc",
    "approx", "fig", "no", "vol", "pp", "ed", "al", "inc", "ltd", "co",
}


def _after_abbreviation(text: str, pos: int) -> bool:
    """True if the '.' before ``pos`` belongs to an abbreviation/initial."""
    i = pos - 1
    while i >= 0 and text[i] in " \t":
        i -= 1
    if i < 0 or text[i] != ".":
        return False
    j = i - 1
    while j >= 0 and text[j].isalpha():
        j -= 1
    word = text[j + 1:i].lower()
    return len(word) <= 1 or word in _ABBREVIATIONS


_CONTRACTIONS = {
    "don't", "can't", "won't", "isn't", "aren't", "wasn't", "weren't",
    "hasn't", "haven't", "hadn't", "couldn't", "wouldn't", "shouldn't",
    "didn't", "doesn't", "ain't", "i'm", "i've", "i'll", "i'd", "you're",
    "you've", "you'll", "you'd", "we're", "we've", "we'll", "they're",
    "they've", "they'll", "it's", "that's", "there's", "here's", "what's",
    "who's", "let's", "o'clock", "could've", "should've", "would've",
    "mustn't", "needn't", "shan't", "ma'am", "y'all",
}


# ---------------------------------------------------------------------------
# Individual checks. Each appends Issue objects to ``issues``.
# ---------------------------------------------------------------------------

def _check_spelling(text, tokens, spelling, issues, skip_spans):
    unknown_spans: set[tuple[int, int]] = set()
    for match in tokens:
        word, start, end = match.group(), match.start(), match.end()
        if any(s <= start < e for s, e in skip_spans):
            continue
        lower = word.lower().replace("\u2019", "'")
        if len(lower) < 3 or word.isupper():
            continue  # short words and acronyms: too many false positives
        sentence_start = _is_sentence_start(text, start)
        if word[:1].isupper() and not sentence_start and not word.isupper():
            continue  # capitalised mid-sentence: assume a proper noun
        # Possessives and contractions: check the base word.
        base = lower
        if base in _CONTRACTIONS:
            continue
        if base.endswith("'s"):
            base = base[:-2]
        elif base.endswith("s'"):
            base = base[:-2]
        if "'" in base:
            continue  # other apostrophe forms: leave them alone
        if base in _MISSING_APOSTROPHE or base == "alot":
            continue  # the grammar check gives a clearer message
        uk = spelling.uk_form_of(base)
        if uk is not None:
            fix = _match_case(word, uk)
            if lower.endswith("'s"):
                fix += "'s"
            issues.append(Issue(
                UK_SPELLING, start, end,
                f"\u201c{word}\u201d is the US spelling; Irish/UK style "
                f"prefers \u201c{fix}\u201d.",
                suggestion=fix, alternatives=[fix], safe=False))
            continue
        if spelling.is_known(base):
            continue
        suggestions = spelling.suggestions(base)
        if sentence_start and word[:1].islower():
            suggestions = [s[:1].upper() + s[1:] for s in suggestions]
        elif word[:1].isupper():
            suggestions = [s[:1].upper() + s[1:] for s in suggestions]
        single = len(suggestions) == 1
        issues.append(Issue(
            SPELLING, start, end,
            f"\u201c{word}\u201d may be misspelt."
            + (f" Did you mean \u201c{suggestions[0]}\u201d?"
               if suggestions else ""),
            suggestion=suggestions[0] if suggestions else None,
            alternatives=suggestions,
            # Only auto-apply when there is exactly one clear candidate.
            safe=single))
        unknown_spans.add((start, end))
    return unknown_spans


def _check_repeated_words(text, tokens, issues):
    allowed = {"had", "that", "ha", "bye", "so", "very", "no"}
    for prev, cur in zip(tokens, tokens[1:]):
        between = text[prev.end():cur.start()]
        if between.strip() or "\n\n" in between:
            continue  # punctuation or a paragraph break between them
        if prev.group().lower() != cur.group().lower():
            continue
        if prev.group().lower() in allowed:
            continue
        issues.append(Issue(
            REPEATED, prev.end(), cur.end(),
            f"\u201c{cur.group()}\u201d is repeated.",
            suggestion="", alternatives=[""], safe=True))


def _check_capitalisation(text, tokens, issues, unknown_spans):
    for match in tokens:
        word, start, end = match.group(), match.start(), match.end()
        lower = word.lower()
        if lower == "i":
            issues.append(Issue(
                CAPITALISATION, start, end,
                "The pronoun \u201ci\u201d should be capitalised.",
                suggestion="I", alternatives=["I"], safe=True))
            continue
        if lower.startswith("i'") and lower in {"i'm", "i've", "i'll", "i'd"}:
            fix = "I" + word[1:]
            issues.append(Issue(
                CAPITALISATION, start, end,
                f"\u201c{word}\u201d should start with a capital I.",
                suggestion=fix, alternatives=[fix], safe=True))
            continue
        if (start, end) in unknown_spans:
            continue  # spelling fix already capitalises where needed
        if word[:1].islower() and _is_sentence_start(text, start) \
                and not _after_abbreviation(text, start):
            # Only flag at the very start or after sentence punctuation,
            # not after every line break (lists, headings, verse).
            i = start - 1
            while i >= 0 and text[i] in " \t\"'\u201c\u2018(":
                i -= 1
            if i < 0 or text[i] in _SENTENCE_END:
                fix = word[:1].upper() + word[1:]
                issues.append(Issue(
                    CAPITALISATION, start, end,
                    "Sentences should start with a capital letter.",
                    suggestion=fix, alternatives=[fix], safe=True))


_DAYS_MONTHS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday", "january", "february", "april", "june", "july", "september",
    "october", "november", "december",
}  # may / march / august excluded: they are also ordinary words


def _check_days_months(tokens, issues):
    for match in tokens:
        word = match.group()
        if word.lower() in _DAYS_MONTHS and word[:1].islower():
            fix = word[:1].upper() + word[1:]
            issues.append(Issue(
                CAPITALISATION, match.start(), match.end(),
                f"\u201c{word}\u201d should be capitalised: \u201c{fix}\u201d.",
                suggestion=fix, alternatives=[fix], safe=False))


def _check_punctuation(text, issues):
    # Double spaces (not indentation at line start)
    for m in re.finditer(r"(?<=\S) {2,}(?=\S)", text):
        issues.append(Issue(
            PUNCTUATION, m.start(), m.end(),
            "Double space; a single space is standard.",
            suggestion=" ", alternatives=[" "], safe=True))
    # Space before punctuation
    for m in re.finditer(r"(?<=[A-Za-z0-9])(\s+)([.,;:!?])", text):
        if text[m.end():m.end() + 2] == "..":
            continue  # spaced ellipsis
        issues.append(Issue(
            PUNCTUATION, m.start(), m.end(),
            f"No space is needed before \u201c{m.group(2)}\u201d.",
            suggestion=m.group(2), alternatives=[m.group(2)], safe=True))
    # Missing space after punctuation
    for m in re.finditer(r"([a-z])([.,;:!?])([A-Z])", text):
        issues.append(Issue(
            PUNCTUATION, m.start(), m.end(),
            "Missing space after punctuation.",
            suggestion=f"{m.group(1)}{m.group(2)} {m.group(3)}",
            alternatives=[f"{m.group(1)}{m.group(2)} {m.group(3)}"],
            safe=True))
    for m in re.finditer(r"([a-z]{2,})([,;:])([a-z]{2,})", text):
        issues.append(Issue(
            PUNCTUATION, m.start(), m.end(),
            "Missing space after punctuation.",
            suggestion=f"{m.group(1)}{m.group(2)} {m.group(3)}",
            alternatives=[f"{m.group(1)}{m.group(2)} {m.group(3)}"],
            safe=False))
    # Doubled punctuation (ellipsis of three dots is fine)
    for m in re.finditer(r"([.,;:!?])\1+", text):
        run = m.group()
        if run == "...":
            continue
        fix = "..." if run[0] == "." and len(run) > 3 else run[0]
        issues.append(Issue(
            PUNCTUATION, m.start(), m.end(),
            f"Doubled punctuation \u201c{run}\u201d.",
            suggestion=fix, alternatives=[fix],
            safe=run[0] not in "!?"))
    # Space just inside brackets
    for m in re.finditer(r"\(\s+(?=\S)|(?<=\S)\s+\)", text):
        fix = "(" if m.group().startswith("(") else ")"
        issues.append(Issue(
            PUNCTUATION, m.start(), m.end(),
            "No space is needed just inside brackets.",
            suggestion=fix, alternatives=[fix], safe=True))
    _check_unmatched(text, issues)


def _check_unmatched(text, issues):
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    for i, ch in enumerate(text):
        if ch in "([{":
            stack.append((ch, i))
        elif ch in pairs:
            if stack and stack[-1][0] == pairs[ch]:
                stack.pop()
            else:
                issues.append(Issue(
                    PUNCTUATION, i, i + 1,
                    f"Unmatched closing \u201c{ch}\u201d with no opening "
                    f"\u201c{pairs[ch]}\u201d."))
    for ch, i in stack:
        issues.append(Issue(
            PUNCTUATION, i, i + 1,
            f"Unmatched opening \u201c{ch}\u201d is never closed."))
    # Double quotes, per paragraph
    for para in re.finditer(r"[^\n]+", text):
        quotes = [m.start() for m in re.finditer(r'"', para.group())]
        if len(quotes) % 2 == 1:
            pos = para.start() + quotes[-1]
            issues.append(Issue(
                PUNCTUATION, pos, pos + 1,
                "Odd number of double quotes in this paragraph; "
                "one quotation mark may be missing."))
    opens = [m.start() for m in re.finditer("\u201c", text)]
    closes = [m.start() for m in re.finditer("\u201d", text)]
    if len(opens) != len(closes):
        pos = (opens or closes)[-1]
        issues.append(Issue(
            PUNCTUATION, pos, pos + 1,
            "Curly quotation marks do not pair up in this document."))


# a / an -------------------------------------------------------------------

_AN_EXCEPTIONS = {  # silent h: take "an"
    "hour", "hours", "hourly", "honest", "honestly", "honesty",
    "honor", "honour", "honorable", "honourable", "heir", "heirs",
    "heirloom", "heiress",
}
_A_EXCEPTIONS = {  # vowel letter, consonant sound: take "a"
    "one", "once", "european", "europeans", "eulogy", "euphemism",
    "euphemisms", "ewe", "ewes", "ukulele", "ukuleles", "user", "users",
    "useful", "useless", "usual", "usually", "utility", "utilities",
    "utensil", "utensils", "university", "universities", "unicorn",
    "unicorns", "uniform", "uniforms", "unique", "unit", "units",
    "united", "union", "unions", "universe", "universal", "unison",
    "unilateral", "ufo", "ouija", "eucalyptus",
}


def _needed_article(next_word: str) -> str:
    lower = next_word.lower()
    if next_word.isupper() and len(next_word) > 1:
        return "an" if next_word[0] in "AEIOUFHLMNRSX" else "a"
    if lower in _AN_EXCEPTIONS:
        return "an"
    if lower in _A_EXCEPTIONS:
        return "a"
    return "an" if lower[:1] in "aeiou" else "a"


def _check_a_an(text, issues):
    for m in re.finditer(r"\b(a|an|A|An)\s+([A-Za-z]+)", text):
        article, next_word = m.group(1), m.group(2)
        needed = _needed_article(next_word)
        if article.lower() == needed:
            continue
        fix = _match_case(article, needed)
        issues.append(Issue(
            GRAMMAR, m.start(1), m.end(1),
            f"Use \u201c{fix} {next_word}\u201d, not "
            f"\u201c{article} {next_word}\u201d.",
            suggestion=fix, alternatives=[fix], safe=True))


# Common grammar confusions (only where detection is safe) ------------------

_GRAMMAR_PATTERNS: list[tuple[re.Pattern, object, str]] = [
    (re.compile(r"\b(could|should|would|must) of\b", re.I),
     lambda m: f"{m.group(1)} have",
     "\u201c{0}\u201d should be \u201c{1}\u201d."),
    (re.compile(r"\byour (welcome|going|coming|doing|getting|looking|"
                r"trying|being|right|wrong)\b", re.I),
     lambda m: f"you're {m.group(1)}",
     "\u201c{0}\u201d should be \u201c{1}\u201d (you are)."),
    (re.compile(r"\btheir (is|are|was|were)\b", re.I),
     lambda m: f"there {m.group(1)}",
     "\u201c{0}\u201d should be \u201c{1}\u201d."),
    (re.compile(r"\btheir (going|coming|doing)\b", re.I),
     lambda m: f"they're {m.group(1)}",
     "\u201c{0}\u201d should be \u201c{1}\u201d (they are)."),
    (re.compile(r"\bits (a|an|the|not|going|been|time|important)\b", re.I),
     lambda m: f"it's {m.group(1)}",
     "\u201c{0}\u201d should be \u201c{1}\u201d (it is)."),
    (re.compile(r"\b(they|we|you) was\b", re.I),
     lambda m: f"{m.group(1)} were",
     "\u201c{0}\u201d should be \u201c{1}\u201d."),
    (re.compile(r"\b(he|she|it) don't\b", re.I),
     lambda m: f"{m.group(1)} doesn't",
     "\u201c{0}\u201d should be \u201c{1}\u201d."),
    (re.compile(r"\b(they|we|you|i) doesn't\b", re.I),
     lambda m: f"{m.group(1)} don't",
     "\u201c{0}\u201d should be \u201c{1}\u201d."),
    (re.compile(r"\bthere is (many|several|few|two|three|four|five|"
                r"six|seven|eight|nine|ten)\b", re.I),
     lambda m: f"there are {m.group(1)}",
     "\u201c{0}\u201d should be \u201c{1}\u201d."),
    (re.compile(r"\bmore (better|worse|easier|faster|bigger|smaller|"
                r"harder|sooner)\b", re.I),
     lambda m: m.group(1),
     "\u201c{0}\u201d is a double comparative; use \u201c{1}\u201d."),
    (re.compile(r"\balot\b", re.I),
     lambda m: "a lot",
     "\u201c{0}\u201d should be two words: \u201c{1}\u201d."),
]

_MISSING_APOSTROPHE = {
    "dont": "don't", "cant": "can't", "wont": "won't", "isnt": "isn't",
    "arent": "aren't", "wasnt": "wasn't", "werent": "weren't",
    "hasnt": "hasn't", "havent": "haven't", "hadnt": "hadn't",
    "couldnt": "couldn't", "wouldnt": "wouldn't", "shouldnt": "shouldn't",
    "didnt": "didn't", "doesnt": "doesn't",
}


def _check_grammar(text, tokens, issues):
    for pattern, build, template in _GRAMMAR_PATTERNS:
        for m in pattern.finditer(text):
            fix = _match_case(m.group(), build(m))
            issues.append(Issue(
                GRAMMAR, m.start(), m.end(),
                template.format(m.group(), fix),
                suggestion=fix, alternatives=[fix], safe=False))
    for match in tokens:
        lower = match.group().lower()
        if lower in _MISSING_APOSTROPHE:
            fix = _match_case(match.group(), _MISSING_APOSTROPHE[lower])
            issues.append(Issue(
                GRAMMAR, match.start(), match.end(),
                f"\u201c{match.group()}\u201d needs an apostrophe: "
                f"\u201c{fix}\u201d.",
                suggestion=fix, alternatives=[fix], safe=True))


def _check_consistency(text, tokens, issues):
    """Flag documents that mix US and UK forms of the same word."""
    seen: dict[str, dict[str, tuple[int, int, str]]] = {}
    for match in tokens:
        lower = match.group().lower()
        if lower in US_TO_UK:
            seen.setdefault(US_TO_UK[lower], {}).setdefault(
                "us", (match.start(), match.end(), match.group()))
        elif lower in _UK_PAIR_FORMS:
            seen.setdefault(lower, {}).setdefault(
                "uk", (match.start(), match.end(), match.group()))
    for uk_form, forms in seen.items():
        if "us" not in forms or "uk" not in forms:
            continue
        us_start, us_end, us_word = forms["us"]
        uk_word = forms["uk"][2]
        fix = _match_case(us_word, uk_form)
        issues.append(Issue(
            CONSISTENCY, us_start, us_end,
            f"This document uses both \u201c{us_word}\u201d and "
            f"\u201c{uk_word}\u201d. Standardise on the Irish/UK "
            f"spelling \u201c{fix}\u201d.",
            suggestion=fix, alternatives=[fix], safe=False))


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def _syllables(word: str) -> int:
    word = word.lower().strip("'")
    if not word:
        return 0
    groups = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith(("le", "ee", "ye")):
        groups -= 1
    return max(1, groups)


def split_sentences(text: str) -> list[tuple[int, int, str]]:
    """Return (start, end, sentence) spans."""
    spans = []
    for m in re.finditer(r"[^.!?\n]+(?:[.!?]+|$)", text):
        sentence = m.group().strip()
        if sentence:
            spans.append((m.start(), m.end(), sentence))
    return spans


def compute_stats(text: str) -> Stats:
    words = _WORD_RE.findall(text)
    sentences = split_sentences(text)
    stats = Stats(words=len(words), sentences=len(sentences),
                  characters=len(text))
    if sentences:
        stats.average_sentence_length = len(words) / len(sentences)
        stats.long_sentences = sum(
            1 for _, _, s in sentences if len(_WORD_RE.findall(s)) > 30)
    if words and sentences:
        syllables = sum(_syllables(w) for w in words)
        stats.flesch_reading_ease = round(
            206.835
            - 1.015 * (len(words) / len(sentences))
            - 84.6 * (syllables / len(words)), 1)
    return stats


def _check_long_sentences(text, issues):
    for start, end, sentence in split_sentences(text):
        count = len(_WORD_RE.findall(sentence))
        if count > 30:
            issues.append(Issue(
                STYLE, start, end,
                f"Long sentence ({count} words). Consider splitting it "
                f"for readability."))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_text(text: str, spelling: SpellingService | None = None,
               dismissed: set | None = None) -> list[Issue]:
    """Run all offline checks and return issues sorted by position."""
    spelling = spelling or SpellingService()
    tokens = list(_WORD_RE.finditer(text))
    skip_spans = [(m.start(), m.end()) for m in _URL_RE.finditer(text)]
    issues: list[Issue] = []
    unknown_spans = _check_spelling(text, tokens, spelling, issues,
                                    skip_spans)
    _check_repeated_words(text, tokens, issues)
    _check_capitalisation(text, tokens, issues, unknown_spans)
    _check_days_months(tokens, issues)
    _check_punctuation(text, issues)
    _check_a_an(text, issues)
    _check_grammar(text, tokens, issues)
    _check_consistency(text, tokens, issues)
    _check_long_sentences(text, issues)

    # De-duplicate exact repeats, attach excerpt/original, sort.
    unique: dict[tuple, Issue] = {}
    for issue in issues:
        key = (issue.category, issue.start, issue.end, issue.suggestion)
        unique.setdefault(key, issue)
    result = sorted(unique.values(), key=lambda i: (i.start, i.end))
    for issue in result:
        issue.original = text[issue.start:issue.end]
        issue.excerpt = sentence_excerpt(text, issue.start, issue.end)
    if dismissed:
        result = [i for i in result if i.signature not in dismissed]
    return result


def apply_fix(text: str, issue: Issue, replacement: str | None = None) -> str:
    """Apply one issue's fix, returning the corrected text."""
    fix = issue.suggestion if replacement is None else replacement
    if fix is None:
        return text
    return text[:issue.start] + fix + text[issue.end:]


def apply_safe_fixes(text: str, issues: list[Issue]) -> tuple[str, int]:
    """Apply every safe, non-overlapping fix. Returns (text, count)."""
    safe = [i for i in issues if i.safe and i.suggestion is not None]
    safe.sort(key=lambda i: i.start)
    chosen: list[Issue] = []
    last_end = -1
    for issue in safe:
        if issue.start >= last_end:
            chosen.append(issue)
            last_end = issue.end
    # Apply from the end backwards so earlier offsets stay valid.
    for issue in reversed(chosen):
        text = apply_fix(text, issue)
    return text, len(chosen)
