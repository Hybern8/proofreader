"""Offline spelling service with an Irish/UK English layer.

Engine: pyspellchecker (MIT licence), which bundles an English word-frequency
dictionary derived from public-domain / permissively licensed corpora. That
dictionary is US-leaning (``organise`` and ``colour`` are not in it), so this
module adds:

* a curated US -> UK spelling map (colour, centre, organise, travelling, ...)
  whose UK forms are accepted and whose US forms are flagged with the UK
  spelling as the suggestion;
* extra accepted UK / modern words the base dictionary misses
  (``cheque``, ``kerb``, ``programme``, ``proofreader``, ...).

Everything runs locally; no network access is used or needed.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Curated US -> UK pairs (base forms; derived forms are generated below).
# Pairs where the US form is also correct UK English in another sense
# (program for computers, license as a verb, meter as a device, curb/tyre
# as verbs, story, draft, check, practice as a noun) are NOT flagged;
# their UK counterparts are only added to the accepted set.
# ---------------------------------------------------------------------------

_FLAGGED_PAIRS: dict[str, str] = {
    # -or -> -our
    "color": "colour", "favor": "favour", "honor": "honour",
    "labor": "labour", "neighbor": "neighbour", "behavior": "behaviour",
    "flavor": "flavour", "humor": "humour", "harbor": "harbour",
    "armor": "armour", "rumor": "rumour", "vigor": "vigour",
    "endeavor": "endeavour", "favorite": "favourite", "favorable": "favourable",
    "honorable": "honourable",
    # -er -> -re
    "center": "centre", "theater": "theatre", "fiber": "fibre",
    "liter": "litre", "caliber": "calibre", "somber": "sombre",
    "meager": "meagre", "luster": "lustre", "saber": "sabre",
    # -ense -> -ence
    "defense": "defence", "offense": "offence", "pretense": "pretence",
    # doubled consonants / -l, -ll
    "traveling": "travelling", "traveler": "traveller",
    "canceled": "cancelled", "canceling": "cancelling",
    "modeling": "modelling", "labeled": "labelled", "labeling": "labelling",
    "fueling": "fuelling", "fueled": "fuelled",
    "enroll": "enrol", "fulfill": "fulfil", "skillful": "skilful",
    "willful": "wilful", "installment": "instalment",
    "aging": "ageing", "acknowledgment": "acknowledgement",
    # miscellaneous
    "jewelry": "jewellery", "pajamas": "pyjamas", "gray": "grey",
    "aluminum": "aluminium", "sulfur": "sulphur", "mold": "mould",
    "plow": "plough", "donut": "doughnut", "fetus": "foetus",
    "estrogen": "oestrogen", "diarrhea": "diarrhoea", "anemia": "anaemia",
    "leukemia": "leukaemia", "analyze": "analyse", "paralyze": "paralyse",
    "catalyze": "catalyse", "catalog": "catalogue", "mom": "mum",
    "gotten": "got", "checkered": "chequered", "sulfate": "sulphate",
    "hemoglobin": "haemoglobin", "pediatric": "paediatric",
    "gynecology": "gynaecology", "archeology": "archaeology",
    "encyclopedia": "encyclopaedia", "medieval": "mediaeval",
    "maneuver": "manoeuvre", "sizable": "sizeable", "likable": "likeable",
    "ageing": "ageing",
}

# -ize verbs -> -ise (Irish/UK house style; Oxford -ize is also acceptable
# in the UK, so the UI wording says "style prefers", not "wrong").
_IZE_VERBS = [
    "organize", "recognize", "apologize", "criticize", "emphasize",
    "minimize", "maximize", "summarize", "characterize", "specialize",
    "memorize", "authorize", "familiarize", "hospitalize", "industrialize",
    "modernize", "nationalize", "privatize", "standardize", "centralize",
    "generalize", "itemize", "legalize", "localize", "materialize",
    "mobilize", "normalize", "optimize", "popularize", "prioritize",
    "publicize", "randomize", "rationalize", "stabilize", "symbolize",
    "synchronize", "utilize", "visualize", "customize", "digitize",
    "energize", "finalize", "harmonize", "minimise", "realize",
    "civilize", "colonize", "computerize", "democratize", "economize",
    "formalize", "globalize", "humanize", "idealize", "legalize",
    "mechanize", "memorialize", "minimize", "naturalize", "neutralize",
    "personalize", "politicize", "popularize", "rationalize", "regularize",
    "revolutionize", "romanticize", "socialize", "sterilize", "subsidize",
    "terrorize", "urbanize", "vandalize", "vaporize", "victimize",
    "westernize", "womanize", "agonize", "antagonize", "categorize",
    "centralize", "criticize", "dramatize", "emphasize", "fossilize",
    "fraternize", "hypnotize", "immunize", "minimize", "mineralize",
    "modernize", "organize", "oxidize", "pasteurize", "patronize",
    "plagiarize", "polarize", "pressurize", "privatize", "randomize",
    "rationalize", "realize", "recognize", "regularize", "reorganize",
    "standardize", "summarize", "symbolize", "synchronize", "utilize",
    "vocalize", "memorize", "minimize", "maximize", "optimize",
]

# Accepted in UK English but never flagged in their US-looking form.
_ACCEPT_ONLY = {
    "programme", "programmes", "licence", "licences", "practise",
    "practised", "practising", "metre", "metres", "cheque", "cheques",
    "kerb", "kerbs", "tyre", "tyres", "storey", "storeys", "draught",
    "draughts", "dialogue", "dialogues", "analogue", "analogues",
    "foetus", "oestrogen", "whilst", "amongst", "learnt", "burnt",
    "spelt", "dreamt", "leapt", "towards", "judgement", "judgements",
    "acknowledgement", "ageing", "enrolment", "fulfilment", "skilful",
    "wilful", "instalment", "instalments", "moustache", "pyjamas",
    "doughnut", "doughnuts", "aluminium", "sulphur", "grey", "mum",
    "mam", "mammy", "lads", "craic", "grand", "favourite", "favourites",
    "behaviour", "behaviours", "organise", "organised", "organising",
    "organisation", "organisations", "realise", "realised", "realising",
    "recognise", "recognised", "apologise", "apologised", "centre",
    "centres", "theatre", "theatres", "colour", "colours", "coloured",
    "colouring", "favour", "favours", "favoured", "honour", "honours",
    "labour", "neighbour", "neighbours", "defence", "offence",
    "travelling", "traveller", "travellers", "cancelled", "modelling",
    "labelled", "fuelling", "jewellery", "analyse", "analysed",
    "catalogue", "catalogues", "mediaeval", "encyclopaedia",
    "manoeuvre", "manoeuvres", "haemoglobin", "paediatric", "anaemia",
    "diarrhoea", "leukaemia", "foetal", "oestrogens",
    # modern / technical words base dictionaries often miss
    "proofreader", "proofreaders", "proofread", "proofreading",
    "ebook", "ebooks", "website", "websites", "online", "email",
    "emails", "internet", "smartphone", "smartphones", "laptop",
    "laptops", "wifi", "app", "apps", "download", "downloaded",
    "upload", "uploaded", "spreadsheet", "spreadsheets", "frugal",
    "frugality", "whatsapp", "instagram", "youtube", "tiktok",
    "euro", "euros", "cent", "cents",
}


def _derived_forms(us: str, uk: str) -> dict[str, str]:
    """Generate common derived forms for a US->UK pair."""
    out = {us: uk}
    # plural / third person
    if us.endswith(("s", "x", "z", "ch", "sh")):
        out[us + "es"] = uk + "es"
    elif us.endswith("y") and len(us) > 1 and us[-2] not in "aeiou":
        out[us[:-1] + "ies"] = uk[:-1] + "ies"
    else:
        out[us + "s"] = uk + "s"
    # past tense
    if us.endswith("e"):
        out[us + "d"] = uk + "d"
    elif us.endswith("y") and len(us) > 1 and us[-2] not in "aeiou":
        out[us[:-1] + "ied"] = uk[:-1] + "ied"
    else:
        out[us + "ed"] = uk + "ed"
    # -ing (drop silent e)
    us_stem = us[:-1] if us.endswith("e") and not us.endswith("ee") else us
    uk_stem = uk[:-1] if uk.endswith("e") and not uk.endswith("ee") else uk
    out[us_stem + "ing"] = uk_stem + "ing"
    # adverb / noun endings where they read naturally
    out[us + "ly"] = uk + "ly"
    return out


def _build_maps() -> tuple[dict[str, str], set[str]]:
    us_to_uk: dict[str, str] = {}
    for us, uk in _FLAGGED_PAIRS.items():
        if us == uk:
            continue
        us_to_uk.update(_derived_forms(us, uk))
    for verb in set(_IZE_VERBS):
        if not verb.endswith("ize"):
            continue
        uk_verb = verb[:-3] + "ise"
        us_to_uk.update(_derived_forms(verb, uk_verb))
        # -ization -> -isation, -izer -> -iser
        stem_us, stem_uk = verb[:-3], uk_verb[:-3]
        us_to_uk[stem_us + "ization"] = stem_uk + "isation"
        us_to_uk[stem_us + "izations"] = stem_uk + "isations"
        us_to_uk[stem_us + "izer"] = stem_uk + "iser"
        us_to_uk[stem_us + "izers"] = stem_uk + "isers"
    # A few generated forms are not real words / would be wrong; drop them.
    for bad in ("moms", "gottens", "grayly", "momly", "gottenly",
                "diarrheas", "anemias", "leukemias"):
        us_to_uk.pop(bad, None)
    uk_forms = set(us_to_uk.values()) | _ACCEPT_ONLY
    return us_to_uk, uk_forms


US_TO_UK, UK_FORMS = _build_maps()


class SpellingService:
    """Wraps pyspellchecker with the UK layer and a suggestion cache."""

    def __init__(self, personal_words: set[str] | None = None) -> None:
        self._spell = None  # lazy: dictionary load takes a moment
        self.personal_words = {w.lower() for w in (personal_words or set())}
        self._suggestion_cache: dict[str, list[str]] = {}

    # -- dictionary access -------------------------------------------------
    def _checker(self):
        if self._spell is None:
            from spellchecker import SpellChecker

            self._spell = SpellChecker(language="en")
        return self._spell

    def add_personal_word(self, word: str) -> None:
        self.personal_words.add(word.strip().lower())

    def is_known(self, word_lower: str) -> bool:
        if not word_lower:
            return True
        if word_lower in self.personal_words or word_lower in UK_FORMS:
            return True
        return bool(self._checker().known([word_lower]))

    def uk_form_of(self, word_lower: str) -> str | None:
        """UK spelling if ``word_lower`` is a flagged US form, else None."""
        return US_TO_UK.get(word_lower)

    def suggestions(self, word_lower: str, limit: int = 3) -> list[str]:
        """Spelling suggestions, converted to UK forms where applicable."""
        if word_lower in self._suggestion_cache:
            return list(self._suggestion_cache[word_lower][:limit])
        result: list[str] = []
        if len(word_lower) <= 16:
            checker = self._checker()
            candidates = checker.candidates(word_lower) or set()
            freq = checker.word_frequency
            ranked = sorted(candidates, key=lambda w: -freq[w])
            for cand in ranked:
                uk = US_TO_UK.get(cand, cand)
                if uk not in result and uk != word_lower:
                    result.append(uk)
        self._suggestion_cache[word_lower] = result
        return list(result[:limit])

    def candidate_count(self, word_lower: str) -> int:
        if len(word_lower) > 16:
            return 0
        return len(self._checker().candidates(word_lower) or set())
