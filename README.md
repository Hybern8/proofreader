# Proofreader

A Windows desktop proofreading app — **offline first, optional AI later**
(the hybrid plan). Version 1 runs entirely on your PC: no network calls,
no API keys, and the text you check never leaves the machine.

## What v1 does

- Paste text in, or open **.txt**, **.docx** and **.pdf** files
  (originals are never modified; exports are always new files)
- Offline checks for:
  - spelling, with an Irish/UK English layer — *organise*, *colour*,
    *cheque* and friends are accepted, US spellings are flagged with the
    UK form suggested
  - repeated words (*the the*)
  - capitalisation (sentence starts, standalone *i*, days and months)
  - punctuation (space before punctuation, missing space after, doubled
    punctuation, double spaces, unmatched quotes and brackets)
  - common grammar mistakes (*a/an* agreement, *could of*, *your
    welcome*, *their is*, *its a*, missing apostrophes, simple
    subject–verb patterns)
  - inconsistent spellings (mixing *organise* and *organize* in one
    document)
  - long sentences (over 30 words)
- Issue list with category, explanation and suggested fix; clicking an
  issue highlights it in the text
- Accept or dismiss suggestions one by one, or **Apply all safe fixes**
  for the deterministic ones (repeated words, double spaces,
  capitalisation, *a/an*, unambiguous single-candidate spelling fixes)
- Personal dictionary, saved in `%APPDATA%\Proofreader`, so names and
  terms stop being flagged
- Word/sentence counts, average sentence length and Flesch reading ease
- Export the corrected document as **.txt** or **.docx**, plus a
  proofreading report (issues by category, accepted/dismissed counts,
  readability stats)

## The hybrid plan

The toolbar has a disabled **“Optional AI check — coming later”** button.
V1 is the offline engine; a future version can add AI checking behind the
interface in `src/proofreader/ai.py` without redesigning the app. Until
then, nothing is sent anywhere.

## How it is built

- Python + Tkinter GUI (`src/app.py`), pure checking engine in
  `src/proofreader/` (no GUI or network code in the engine)
- Spelling: [pyspellchecker](https://github.com/barrust/pyspellchecker)
  (MIT licence) with a curated US→UK spelling layer on top, because its
  bundled English dictionary is US-leaning. The dictionary data files are
  bundled into the packaged app via `collect_data_files` in the
  PyInstaller spec, and CI smoke-tests them with
  `Proofreader.exe --self-test`
- PDF text extraction: [pypdf](https://github.com/py-pdf/pypdf)
  (BSD-3-Clause). Scanned/image PDFs have no embedded text and are
  reported as such (they need OCR first)
- Word .docx reading/writing uses only the Python standard library
  (a .docx is a zip of XML), so no extra dependency is bundled
- Packaged with PyInstaller (one-folder, windowed) and installed with a
  single per-user Inno Setup installer — all dependencies contained, no
  admin rights needed

## Running from source

```bash
pip install -r requirements.txt
python run.py
python run.py --self-test   # headless engine smoke test
python -m pytest tests/ -q  # needs requirements-dev.txt
```

## Building the Windows installer

Push to `main` (or run the workflow manually) and GitHub Actions
(`.github/workflows/build-windows.yml`) will, on `windows-latest` with
Python 3.12: install dependencies, run the tests, build with PyInstaller,
smoke-test the packaged exe, compile the Inno Setup installer and upload
**Proofreader-Setup** as a build artifact.
