# PYQ Vault
**A local, universal previous-year question-paper organizer**

Version 1.3 · Python desktop application · Windows-first, with Linux/macOS source compatibility.

PYQ Vault recursively reads PDFs from multiple folders, builds a searchable SQLite catalog, suggests metadata, detects duplicate candidates, and securely moves reviewed files into one organized library. It detects separate answer keys, matches them to question papers and places them next to the matched papers. It also drafts syllabus units, indexes individual questions, finds lexical repetitions, totals explicitly printed marks, exports Excel workbooks, merges PDFs and journals reversible moves. No cloud API, account, token or paid AI service is needed.

## Updating an existing catalog

After updating the source and restarting Vault, open **Paper library → Reclassify unverified**. This uses cached text and original paths, skips verified, already organized and unreadable entries, and leaves the PDFs in place. Use **Review groups** to filter by cause. For a group that shares missing metadata, select related rows and use **Bulk edit**. Rescan files with missing text using OCR.

The scan panel shows PDF counts, percentage, filename, page number, OCR activity and elapsed time. The remaining time is an estimate based on completed PDFs. Large scanned papers can change it significantly. File discovery, duplicate checks and key matching have separate activity indicators. A full PDF count can appear while those checks finish. Cancelling preserves completed records. Run a complete scan before organizing a partially scanned collection.

## Version 1.3 — smarter archive recognition

- Exam dates are recognized from explicit document dates, dated filenames and the nearest dated folder (for example, `QP 2025-Dec`), separately from academic-year ranges, cohort years and regulations. Conflicting actual exam dates and ambiguous sessions still require review.
- Explicit `QP` / `ANS` / `AK` archive filenames identify question papers and answer keys; structured title/code templates supply metadata even if OCR is imperfect. Matching local filenames are prioritized when pairing, without ignoring known exam/set/code conflicts.
- **Select ready** offers a choice to include ready duplicate candidates while keeping every copy. It never deletes files. Confirm proposed moves as before.
- Duplicate and answer-key comparisons reuse parsed metadata and extracted question tokens for larger catalogs.

## 1. Windows quick start

1. Clone the repository or extract its downloaded ZIP into a short, writable folder, e.g. `D:\PYQ_Vault`. Keep the project files together.
2. Install **Python 3.10+** (Python 3.12 recommended) from python.org. Include Tcl/Tk and the Python launcher.
3. Double-click **setup.bat**. It creates a local virtual environment and installs PyMuPDF and openpyxl. An Internet connection is needed for the initial dependency installation.
4. Double-click **run.bat** to start Vault.
5. Once the dependencies are installed, normal scanning, classification, moves and analysis work offline.

Windows may show a warning before executing a downloaded batch file. Inspect the supplied source first; the scripts contain only local setup/run commands. Do not run from within the ZIP viewer.

### PowerShell commands (alternative)

From the extracted project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

No PowerShell execution-policy change or activation script is necessary. If the `py` launcher is unavailable, use `python -m venv .venv`.

### Linux/macOS

Tkinter must be installed for the Python interpreter (on Ubuntu, typically `python3-tk`). Then:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

The source uses cross-platform paths and OS-specific PDF-opening commands. The packaged Windows launcher is not needed on other operating systems.

## 2. OCR setup (optional, recommended for scanned question papers)

Digital, text-based PDFs are readable without OCR. For photographed or scanned papers, install the **Tesseract OCR** command-line engine separately. Vault checks PATH and common Windows installation folders; you can also use **Locate** beside the Tesseract executable field to point to `tesseract.exe` (often in `C:\Program Files\Tesseract-OCR\`). The OCR engine is not bundled in the ZIP or generated executable.

- Set OCR language to `eng` for English, or a supported installed Tesseract language combination such as `eng+hin` or `eng+mar`. Install any additional trained language data independently.
- Enable the OCR checkbox on Scan folders.
- Vault rasterizes sparse-text pages temporarily, runs Tesseract locally and keeps the extracted text in the local catalog. Originals are never converted or overwritten.
- It may take several seconds or longer per page. Poor scans, unusual math symbols, diagrams, handwriting and rotated pages may require manual inspection.
- If Tesseract is missing, you may still scan digital PDFs. A failed OCR attempt is shown in review notes.

On Ubuntu, a system package such as `tesseract-ocr` and the relevant language package can provide the optional engine.

## 3. Try safely with fictional demo papers first

The source does **not** contain user question papers. Generate seven original synthetic PDFs, including a 2024 answer key, to exercise the features:

```powershell
.\.venv\Scripts\python.exe demo_data.py
```

This creates a new `demo_papers` folder (refuses to overwrite an existing folder). It contains nested PDF folders, two years of Statistics papers, a duplicate, a Data Structures paper, an image-only PDF, and a syllabus.

1. Optionally import **example_profiles.json** in Syllabus profiles. All names and topic mappings are illustrative (not any real university's syllabus).
2. On Scan folders, add `demo_papers` and choose a new `organized_demo` destination.
3. Click Scan PDFs. Confirm that no file moves yet.
4. View the catalog, verify any incomplete fields. Use Select ready to select review-free papers and choose whether to keep duplicate candidates.
5. Choose Move selected, inspect the proposed full paths, and confirm only if correct.
6. Go to Move history, select a completed move row, then Undo selected batch. Files return to original locations if safe.
7. Run PYQ analysis and export a workbook. Select two or more PDFs in Paper library to merge in displayed table order.

On your real collection, **make a separate backup first**. Try a small number of duplicate/unknown-format papers before a large move.

## 4. Everyday workflow

### Scan folders

- Add multiple input directories. Their nested ordinary folders are included recursively; overlapping input roots are de-duplicated. Symbolic-link directory trees and symbolic-link PDFs are skipped.
- Pick a distinct destination folder. A library inside one input root is excluded from the scan; do not choose an input inside the destination.
- Scan is read-only with respect to original PDFs. It hashes files, extracts text from all pages, classifies headers and filename hints, and updates the local index. No directories or PDFs are moved until you confirm a move.
- Scans run in a background thread and may be cancelled. Previously completed records remain indexed. A running OCR page can take up to the OCR process timeout to return.
- Each source's file hash is calculated from its contents; edited files invalidate saved verification on rescan.

### Paper library

- Global search matches all entered words across metadata, original paths and full extracted PDF text. Subject and semester dropdowns and a status filter allow narrower views.
- Click column headers to sort. Ctrl/Shift-click selects multiple rows.
- Read the details panel, including classification notes, OCR issues, duplicate candidate IDs and extracted text. Open PDF uses the operating system's default viewer.
- Edit / verify lets you change institution, program, semester, subject, subject code, year, session, exam type, regulation/pattern, paper set and document type. Fields can be `Unknown` instead of guessed. Check verification only after inspecting the actual paper. A bulk edit applies only nonblank metadata fields across selected papers.
- Select ready selects ready, non-organized papers from the visible table and asks whether to include duplicate candidates when present. It never moves anything.
- The score is the proportion of detected core metadata plus a question-paper signal. It is **not a calibrated probability or an accuracy guarantee**. A labeled subject or corroborated title and a clear year can qualify a question paper even with incomplete optional metadata. Unstructured filename-only guesses and conflicting exam dates stay in review; explicitly named archive templates can establish subject identity. Recognized supporting documents, missing files and read errors have separate filters. Duplicate flags may overlap other counts. Check the proposed destinations before confirming a move.
- Reclassify unverified applies newly imported/edited profiles to unverified, non-moved catalog entries, without rereading the PDFs. Rescan if the file changed or OCR was previously unavailable.

### Move selected (the default organization method)

Review the preview carefully. A confirmed move follows this hierarchy:

```text
Your PYQ Library/
  Institution/
    Program/
      Semester 4/
        Statistics for Data Science/
          DS401 - Statistics for Data Science - 2025 - Winter - End Sem - Question Paper.pdf
          DS401 - Statistics for Data Science - 2025 - Winter - End Sem - Answer Key.pdf
          DS401 - Statistics for Data Science - 2024 - Winter - End Sem - Question Paper.pdf
          DS401 - Statistics for Data Science - 2024 - Winter - End Sem - Answer Key.pdf
```

Missing fields appear as Unknown; review them before moving if possible. Pattern/regulation is stored in the catalog and workbook. Parent folders and filenames are sanitized for Windows compatibility. Filename conflicts get numbered suffixes. An existing file is never intentionally overwritten. If a target appears after the preview, that move fails safely instead of replacing it.

### Answer keys and solutions (v1.1)

- Scan question papers and answer keys from any combination of input folders. Vault uses explicit answer-key, model-answer, marking-scheme and solutions labels in PDF headers or filenames to distinguish document types; OCR can help with scans. If a label is missing or misleading, change **Document type** in **Edit / verify**.
- Automatic matching compares subject/code, institution, program, semester, year, session, exam, pattern and paper set when known. Matching filenames and repeated question text provide additional evidence. Known conflicting metadata blocks automatic links. Uncertain or ambiguous matches remain unpaired for review; a key with no match is never automatically moved.
- The default catalog view groups keys below their linked question paper. Use the **No answer key** and **Unpaired keys** status filters and the document-type filter to find gaps. **Open answer key** opens a linked PDF (or lets you choose if there are several). **Open linked paper** works from an answer-key row.
- To resolve an uncertain match, select one answer-key row, click **Pair answer key**, choose the correct paper, and confirm. You can hold a key unpaired or restore automatic matching. Manual links persist until changed or the linked file is replaced/removed. Check the actual exam and set before confirming, since manual pairing can override conflicting metadata.
- When organizing a question paper, Vault adds its linked, readable, nonduplicate answer keys to the move preview, even if a filter hides them. Selecting a key alone can also include its ready, nonduplicate question paper if it is not yet organized. Duplicate candidates are not auto-included; explicitly select any copies you really want to move. Review the full preview, then confirm.
- The key uses the corresponding paper's actual destination folder and filename prefix, including any set label or collision suffix. It will not move if the paper is outside the selected library, unreadable, or fails to move. An answer key found later can be organized beside an already organized paper. A linked pair may have multiple answer-key PDFs; separate copies receive collision suffixes.
- Answer keys and other documents are excluded from repeated-question analysis and marks totals, including when manually verified. The Excel inventory includes document type, linked question-paper ID and pairing notes.
- Upgrading from v1.0 adds the new fields to the existing local catalog without moving, renaming or deleting any PDFs. Existing organized files retain their original names. If an answer key was previously organized in the wrong folder, undo its earlier move and organize it again with the correct pairing.

Matching is heuristic and not a guarantee of correctness. Always check the pairing and destination preview before confirming moves.

Vault implements a **verified move**: it records the intended move in SQLite, creates the destination exclusively, copies and flushes bytes, verifies SHA-256, checks the source hash again and only then removes the original source. This requires enough free disk space for a temporary second copy of each file. It may be slower than ordinary renaming, but protects against cross-drive copying errors and mismatched sources. It preserves ordinary timestamps/permissions on a best-effort basis, not special filesystem attributes. If you modify/delete files externally during a move, recovery may require manual review. Avoid scanning or moving as an administrator, moving network-synced files during sync, or running multiple Vault instances concurrently.

Never select valuable folders without a backup. Keep input and destination paths short, especially on Windows systems with legacy path-length limits. Files that fail to move remain available at their source or verified destination; check the journal and reported errors. Vault does not automatically delete empty folders.

### Duplicate candidates

- Exact duplicates share the same SHA-256 content hash.
- Near duplicates are distinct PDFs with at least 90% similarity in normalized three-word phrase sets. Only extracted text sufficiently long for comparison is considered. Near matching skips different document types and pairs whose known year, session, exam type, subject code or paper set conflict, to reduce false positives across exam sittings.
- Near duplicates can be false positives, e.g. papers that share a header or many repeated questions. Textless scans may need OCR.
- Both files remain in place until you decide whether to move them. Moving explicitly selected duplicates keeps each file separately; nothing is deduplicated by deletion.
- Select ready lets you include duplicate candidates as separate copies or exclude them. No automatic duplicate deletion is provided.

### Syllabus profiles

Profiles are optional and user-created. They allow universal operation without a hard-coded list of colleges or courses. Add each subject's canonical name, aliases, course/subject code, semester, institution and program, as applicable. For instance, use DSA as an alias for Data Structures and Algorithms.

Map unit names to semicolon-separated searchable topic phrases, e.g.:

```text
Unit 1: arrays; stack; queue; linked list
Unit 2: binary search tree; graph traversal; depth first search
```

Import units from a syllabus PDF drafts topics from explicit Unit/Module headings. It does not guarantee complete parsing of complex tables or multi-subject documents. Check the draft against the actual syllabus and save the profile. For syllabi with many subjects, create one profile per subject and paste only the corresponding unit topics. Ties or unmatched questions remain unmapped. Profiles can be imported/exported as JSON using the example file as a template. Reclassify unverified papers after adding profiles.

### PYQ analysis

From the catalog choose Analyze selected / visible, or use Analyze all readable PYQs in the analysis view.

- Identical binary files are counted once in analysis. Catalog fields group repetitions within matching institution, program, semester, subject and course code to reduce accidental cross-subject matches.
- Numbered questions, subparts, page numbers and clearly printed trailing marks are parsed heuristically. Use the Question index and original PDF to verify boundaries. Tables, multi-column layouts, OR choices, detached marks, math expressions and unnumbered questions may need additional review.
- Repeated questions use normalized keyword set Jaccard similarity. The default match threshold is 72%; adjust it from 50% to 95%. Matches are **lexical candidates**, not validated semantic equivalence. Paraphrased questions may be missed, and shared terminology may lead to false positives.
- Distinct-paper counts use paper hashes, with source years, page numbers and paths retained. This is not a verified count of unique exam sittings. Different scans or editions of the same paper may count twice unless you exclude duplicate candidates.
- Unit & marks aggregates parsed questions and explicitly extracted marks by syllabus unit. Missing marks are unknown (never treated as known zero). OR choices and alternative subquestions may inflate summed marks. These are observed totals, not official or guaranteed exam weightage or future question predictions.
- Excel analysis contains repeat sources, unit totals, question index and the definitions/limitations sheet.

### Export and merge

Export inventory writes visible filtered metadata and full PDF paths to an XLSX workbook. Export analysis produces a four-sheet workbook. Choose a different filename or approve any operating-system save prompt if replacing old reports. Merge PDFs creates a new PDF with source bookmarks, in current displayed order; merge refuses an existing output or a source path, and does not alter originals.

### Undo and interruption recovery

Move history stores the source, destination, SHA-256, timestamps, operation result and batch ID. Select a completed move row and choose Undo selected batch. Restoring the original path also uses hash-verification and exclusive creation. If the original path now contains a file, or the moved PDF has been edited, the restoration refuses to overwrite it.

An interrupted move can leave two copies. At startup (or via Reconcile interrupted moves), Vault will only repair an unambiguous journal state: a valid destination with no source, or a valid source with no destination. An `attention` entry means the file locations are ambiguous or changed. **No files are deleted during reconciliation.**

For manual recovery:
1. Close Vault and back up both paths if they exist.
2. Inspect both original and destination paths shown in Move history, comparing PDFs and hashes if needed.
3. If both are intact, decide which is the intended canonical location. Move the extra copy to a separate recovery folder (do not delete it); keep either the original or verified destination at its journaled location.
4. Open Vault and Reconcile interrupted moves. If a journaled file was changed or both are absent, do not fabricate a recovery; restore from backup or contact a maintainer.
5. Continue using the library only after reviewing attention entries.

This is a recovery aid, not a substitute for a backup. The app cannot guarantee recovery from disk failure, simultaneous external edits, database loss or a damaged filesystem.

## 5. Local data & privacy

On Windows the SQLite index is stored at `%LOCALAPPDATA%\PYQVault\catalog.sqlite3`. On Linux/macOS it defaults to `~/.local/share/PYQVault/catalog.sqlite3`. Click Open data folder on the scan page to locate it.

The database contains full PDF-extracted text, metadata, file paths, profiles and move history. It is not encrypted. Never delete this database if you may need undo history. Back it up while the app is closed. Removing missing records removes only index entries without journal history; it cannot delete PDFs. Uninstalling the Python project does not automatically remove your database or organized library.

## 6. Source and tests

```text
PYQ_Vault/
  app.py                     desktop entry point
  setup.bat                  Windows dependency setup
  run.bat                    Windows launcher
  run_tests.bat              test runner
  build_exe.bat              optional Windows executable builder
  requirements.txt
  demo_data.py               fictional PDF generator
  example_profiles.json      fictional subject-profile examples
  pyq_vault/
    engine.py                PDF extraction, OCR, classification and analysis
    store.py                 SQLite, recursive scanning, duplicate checks, move journal
    exports.py               inventory / analysis Excel and PDF merging
    ui.py                    Tkinter desktop interface
  tests/
    test_vault.py            engine and file-operation integration tests
    test_gui.py              UI smoke test when a display is available
```

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The tests use temporary synthetic PDFs and cover classification, syllabus mapping, OCR (when installed), recursion, duplicate detection, manual verification preservation, changed/corrupt file protection, destination conflicts, verified moves, undo/recovery, repeated-question analysis, XLSX and merge. No real library is used.

## 7. Optional Windows executable

If you want an EXE rather than running the Python source, run `build_exe.bat` on your Windows system after setup. It installs PyInstaller and builds a folder-based application at `dist\PYQVault\PYQVault.exe`. Keep the generated folder together. This is an optional build recipe, **not** a prebuilt or verified Windows executable. Tesseract remains a separate optional installation.

## 8. Known limitations / testing status

- This release is a functioning offline source project, not an enterprise-grade document-management system. A universal classifier cannot identify every university's unique exam format. Accuracy depends on text quality, headings and profiles. Treat predicted metadata as suggestions.
- Python/Tkinter is the desktop UI; PyMuPDF, SQLite, openpyxl and optional Tesseract provide the core. Repetition uses transparent local lexical matching, not an LLM or sentence-transformer model. No internet-based classification calls are made.
- Regression tests ran in a Linux execution environment against PyMuPDF 1.26.6 and openpyxl 3.1.5 with Tesseract available. Native windows were not available there, so Windows visual rendering and the optional Windows EXE build remain unverified. The included optional GUI smoke test is for a computer with a working display.
- Very large collections may require longer indexing/duplicate comparisons and memory proportional to the extracted text. Scan smaller batches if needed. The app is designed for a personal PYQ collection, not concurrent network users.

