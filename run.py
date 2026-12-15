"""Entry point for the packaged Proofreader app.

``Proofreader.exe --self-test`` runs the offline engine on a sample with
seeded errors and exits 0 on success. CI uses it to prove the bundled
spelling dictionary works inside the packaged app; it needs no display.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))


def self_test() -> int:
    from proofreader import SpellingService, check_text

    sample = (
        "teh colour of the the organasation was a apple of his eye. "
        "i dont know if its ready , but we will organise it on monday."
    )
    issues = check_text(sample, SpellingService())
    categories = {issue.category for issue in issues}
    expected = {"Spelling", "Repeated word", "Capitalisation",
                "Punctuation", "Grammar"}
    ok = expected.issubset(categories) and len(issues) >= 6
    try:
        print(f"self-test: {len(issues)} issues, "
              f"categories={sorted(categories)}, ok={ok}")
    except Exception:
        pass  # windowed build may have no stdout; exit code is the signal
    return 0 if ok else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    from app import main

    main()
