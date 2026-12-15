"""Engine tests: spelling, UK layer, grammar, punctuation, fixes."""

from proofreader import apply_fix, apply_safe_fixes, check_text
from proofreader.engine import (
    CAPITALISATION,
    CONSISTENCY,
    GRAMMAR,
    PUNCTUATION,
    REPEATED,
    SPELLING,
    STYLE,
    UK_SPELLING,
)


def categories(issues):
    return [i.category for i in issues]


def by_category(issues, category):
    return [i for i in issues if i.category == category]


# -- spelling ---------------------------------------------------------------

def test_misspelling_flagged_with_suggestion(spelling):
    issues = check_text("I will recieve the parcel tomorrow.", spelling)
    spelling_issues = by_category(issues, SPELLING)
    assert len(spelling_issues) == 1
    assert spelling_issues[0].original == "recieve"
    assert spelling_issues[0].suggestion == "receive"


def test_clean_text_has_no_issues(spelling):
    text = ("The quick brown fox jumps over the lazy dog. "
            "We organise our money with simple systems.")
    assert check_text(text, spelling) == []


def test_uk_spellings_accepted(spelling):
    text = ("The colour of the cheque matched the favourite programme "
            "at the theatre in the centre of town.")
    assert by_category(check_text(text, spelling), SPELLING) == []
    assert by_category(check_text(text, spelling), UK_SPELLING) == []


def test_us_spelling_flagged_with_uk_suggestion(spelling):
    issues = check_text("We need to organize the color scheme.", spelling)
    uk = by_category(issues, UK_SPELLING)
    assert {i.original for i in uk} == {"organize", "color"}
    assert {i.suggestion for i in uk} == {"organise", "colour"}
    assert all(not i.safe for i in uk)  # style choice: never auto-applied


def test_proper_nouns_and_acronyms_not_flagged(spelling):
    text = "Then Aoife travelled to Galway and wrote to the BBC about VAT."
    assert by_category(check_text(text, spelling), SPELLING) == []


def test_urls_and_emails_not_flagged(spelling):
    text = "See https://example.com/blog or mail me at a@b.ie."
    assert by_category(check_text(text, spelling), SPELLING) == []


def test_personal_dictionary_word_accepted(spelling):
    from proofreader import SpellingService
    service = SpellingService(personal_words={"zorblax"})
    text = "Zorblax wrote the book. zorblax signed it."
    assert by_category(check_text(text, service), SPELLING) == []


# -- repeated words -----------------------------------------------------------

def test_repeated_word_flagged_and_fix_removes_it(spelling):
    text = "This is the the end."
    issues = by_category(check_text(text, spelling), REPEATED)
    assert len(issues) == 1
    assert issues[0].safe
    assert apply_fix(text, issues[0]) == "This is the end."


def test_legitimate_repeats_not_flagged(spelling):
    text = "He had had enough, and that that was that."
    assert by_category(check_text(text, spelling), REPEATED) == []


# -- capitalisation -----------------------------------------------------------

def test_sentence_start_and_standalone_i(spelling):
    text = "the meeting ended. i went home."
    issues = by_category(check_text(text, spelling), CAPITALISATION)
    fixes = {i.original: i.suggestion for i in issues}
    assert fixes == {"the": "The", "i": "I"}
    assert all(i.safe for i in issues)


def test_day_and_month_capitalisation(spelling):
    issues = check_text("We meet on monday in january.", spelling)
    caps = by_category(issues, CAPITALISATION)
    assert {i.suggestion for i in caps} == {"Monday", "January"}


def test_abbreviation_does_not_trigger_capitalisation(spelling):
    text = "Dr. smith arrived late."  # surname after title: left alone
    caps = by_category(check_text(text, spelling), CAPITALISATION)
    assert caps == []


# -- punctuation --------------------------------------------------------------

def test_space_before_punctuation(spelling):
    text = "Hello , world ."
    issues = by_category(check_text(text, spelling), PUNCTUATION)
    corrected, count = apply_safe_fixes(text, check_text(text, spelling))
    assert corrected == "Hello, world."
    assert count == 2
    assert issues


def test_double_space_and_double_punctuation(spelling):
    text = "Wait  for it,, please.."
    corrected, _ = apply_safe_fixes(text, check_text(text, spelling))
    assert corrected == "Wait for it, please."


def test_missing_space_after_full_stop(spelling):
    text = "It ended.Then we left."
    issues = by_category(check_text(text, spelling), PUNCTUATION)
    assert any(i.suggestion == "d. T" for i in issues)


def test_unmatched_bracket_and_quote(spelling):
    text = 'She said "hello (quietly.'
    issues = by_category(check_text(text, spelling), PUNCTUATION)
    messages = " ".join(i.message for i in issues)
    assert "Unmatched opening" in messages
    assert "double quotes" in messages


def test_ellipsis_is_fine(spelling):
    assert by_category(check_text("Wait... for it.", spelling),
                       PUNCTUATION) == []


# -- grammar ------------------------------------------------------------------

def test_a_an_agreement(spelling):
    text = "It was a apple and an banana, a hour later at an university."
    issues = by_category(check_text(text, spelling), GRAMMAR)
    assert len(issues) == 4
    corrected, _ = apply_safe_fixes(text, check_text(text, spelling))
    assert corrected == ("It was an apple and a banana, an hour later "
                         "at a university.")


def test_common_confusions(spelling):
    text = "Your welcome. Their is a problem and its a big one."
    issues = by_category(check_text(text, spelling), GRAMMAR)
    suggestions = {i.suggestion for i in issues}
    assert "You're welcome" in suggestions
    assert "There is" in suggestions
    assert "it's a" in suggestions


def test_could_of_and_missing_apostrophe(spelling):
    text = "I could of gone, but I dont drive."
    issues = by_category(check_text(text, spelling), GRAMMAR)
    suggestions = {i.suggestion for i in issues}
    assert "could have" in suggestions
    assert "don't" in suggestions


def test_subject_verb_patterns(spelling):
    text = "They was late and he don't care."
    issues = by_category(check_text(text, spelling), GRAMMAR)
    suggestions = {i.suggestion for i in issues}
    assert "They were" in suggestions
    assert "he doesn't" in suggestions


# -- consistency ----------------------------------------------------------------

def test_inconsistent_spelling_flagged(spelling):
    text = "We organise events and organize budgets."
    issues = by_category(check_text(text, spelling), CONSISTENCY)
    assert len(issues) == 1
    assert "organise" in issues[0].message
    assert "organize" in issues[0].message


def test_consistent_uk_spelling_not_flagged(spelling):
    text = "We organise events and organise budgets."
    assert by_category(check_text(text, spelling), CONSISTENCY) == []


# -- style / stats-driven ---------------------------------------------------------

def test_long_sentence_warning(spelling):
    text = " ".join(["word"] * 35) + "."
    issues = by_category(check_text(text, spelling), STYLE)
    assert len(issues) == 1
    assert "35 words" in issues[0].message


# -- applying fixes ---------------------------------------------------------------

def test_apply_safe_fixes_offsets_with_multiple_fixes(spelling):
    text = "the the  cat sat , quietly. i saw a apple."
    corrected, count = apply_safe_fixes(text, check_text(text, spelling))
    assert corrected == "The cat sat, quietly. I saw an apple."
    assert count >= 5


def test_apply_safe_fixes_skips_unsafe(spelling):
    text = "We organize the color scheme."
    corrected, count = apply_safe_fixes(text, check_text(text, spelling))
    assert corrected == text  # UK-style suggestions need a human click
    assert count == 0


def test_dismissed_issues_stay_dismissed(spelling):
    text = "We organize the color scheme."
    issues = check_text(text, spelling)
    dismissed = {issues[0].signature}
    remaining = check_text(text, spelling, dismissed=dismissed)
    assert len(remaining) == len(issues) - 1


def test_issue_excerpt_and_original(spelling):
    text = "First sentence here. Second recieve sentence follows."
    issues = by_category(check_text(text, spelling), SPELLING)
    assert issues[0].original == "recieve"
    assert "Second recieve sentence" in issues[0].excerpt
    assert text[issues[0].start:issues[0].end] == "recieve"
