# zPYQ

A local PDF organizer for previous-year exam papers and answer keys. Choose your folder, check the suggested destination and press **Organize PDFs**. The app scans subfolders, pairs papers and keys, and writes sorted copies in the same run.

## Start on Windows

1. [Download the source ZIP](https://github.com/Tanmay7127/zPYQ-S/archive/refs/heads/main.zip) and use **Extract All**. If you're updating an existing Git checkout, pull the latest main branch instead.
2. Double-click **run.bat**. Keep the console window open while using zPYQ.
3. Click **Choose a folder** or **Paste path**. You can add more folders. The default output sits beside the first input folder with ` - Sorted` added to its name. Use **Browse** to change it.
4. Click **Organize PDFs**, then **Open sorted folder**. No separate approval step is needed for each PDF.

You need Python 3.10 or newer. The standard Windows Python installer includes Tcl/Tk for the folder picker. On the first launch, the launcher creates a local virtual environment and installs PyMuPDF if needed. This installation requires internet access. zPYQ runs on your computer in an Edge or Chrome app window, with your default browser as a fallback. If no window appears, use the private local address printed by the launcher. Do not share that address.

## Optional GPU acceleration on Windows

1. Close zPYQ and double-click **setup_gpu.bat**. Allow several GB of disk space and internet access. You'll need Windows x64, Python 3.10+ to start setup and a compatible NVIDIA driver. Setup checks the existing `.gpu` environment and looks for standard 64-bit CPython 3.12, 3.11 or 3.10. If needed, it uses uv to download a private Python 3.12 under `.gpu-tools`. Leave this folder in place. Your default Python and the app's `.venv` stay unchanged. Setup installs PaddlePaddle 3.2.2 for CUDA 12.6 and PaddleOCR, downloads the mobile models and runs a recognition test.
2. After **GPU test passed**, double-click **run.bat**. In **Settings**, enable **Read unclear scans with OCR** and **Use NVIDIA GPU for OCR**. GPU acceleration is selected automatically after successful setup if OCR is enabled.
3. Start sorting. The reading screen shows **GPU · PaddleOCR** after successful recognition. A digital PDF or cache hit may require no GPU work. If the GPU worker fails, the app uses Tesseract when installed and displays a warning. Check `%LOCALAPPDATA%\zPYQ\gpu.log` for runtime failures.

**If an older setup reported “No matching distribution found”**, run the updated setup again. It backs up an incompatible virtual environment as `.gpu-backup-…` and tries the [official Windows package](https://www.paddlepaddle.org.cn/packages/stable/cu126/paddlepaddle-gpu/) directly if the package index fails. If both attempts fail, check the last pip error above the summary. If the private Python download fails, install standard 64-bit Python 3.12 with the Windows launcher and retry.

One worker reuses the PP-OCRv5 mobile detector and recognizer with a recognition batch size of four. This is a conservative setting for a 6 GB laptop GPU, not a hard memory cap. The GPU accelerates OCR only. A background thread hashes the next PDF while the current file is processed.

### Stopping and resuming

Run **Organize PDFs** again with the same folders after stopping. zPYQ rechecks the files and reuses completed OCR results for identical content with the same recognition engine. It also skips verified copies. Recognition in progress at the time of cancellation may repeat. Older versions did not save these OCR checkpoints. An already running scan cannot switch engines mid-run.

## Academic year folders

The destination contains PDFs under **Academic year → Semester → Branch → Subject → Exam → QP or AK**. The last two folders distinguish question papers from answer keys. Folders are created only when needed.

| Example relative path | Document |
| --- | --- |
| `2021-22/Sem 3/CSE-DS/DBMS/ESE/QP/DBMS SY PYQ 21-22.pdf` | Regular paper |
| `2021-22/Sem 3/CSE-DS/DBMS/ESE/AK/DBMS SY PYQ 21-22.pdf` | Regular key |
| `2021-22/Sem 3/CSE-DS/DBMS/RE-ESE/QP/DBMS SY PYQ 21-22.pdf` | Repeat paper |
| `2021-22/Sem 3/CSE-DS/DBMS/RE-ESE/AK/DBMS SY PYQ 21-22.pdf` | Repeat key |

- **Upgrading** — Finish or stop the previous run. Close zPYQ and its console. Update the app files in place to keep your local GPU setup, or use a fresh extraction and set up GPU acceleration there. Start `run.bat`, use the original source folders and run **Organize PDFs** into a fresh destination. The first upgrade suggests a separate destination ending in ` - Website`. Existing output is untouched. The app can reuse cached OCR for unchanged PDFs using the same engine. Some scans may need OCR for newly required details.
- **Academic years** — The app prefers explicit ranges such as 2021-22 and 2021-2022. For dated exams it assumes July through June. For a lone calendar year it assumes an odd semester falls in the first calendar year and an even semester in the second. Check atypical exam schedules before publishing.
- **Names** — Semesters 1–2 use FY, 3–4 SY, 5–6 TY and 7–8 LY. Subject abbreviations use initials, with Database Management Systems mapped to DBMS. Matched keys inherit the paper's name, including any collision number. Extra distinct keys get an AK suffix.
- **Missing information** — If a batch shares metadata, expand **Fill missing details for this run** before starting. Select only known shared values for the branch, semester, academic year or exam type. The fields reset after starting a run. Re-enter them when repeating that batch. Uncertain papers and unpaired keys stay in Review, with their originals in place. Midterms, internal exams and supporting documents appear in Library as excluded. No review folders, CSVs or logs are automatically written to the destination.
- The app **keeps the originals**, verifies copied bytes, and never replaces an existing PDF. Allow enough disk space for the sorted copies. A file with identical content at the same planned destination counts as already saved. Different content with the same proposed name gets a numbered filename. A PDF filed under two different subjects can have two copies.
- The output can be a subfolder of the input. It is excluded from the scan. Do not choose a destination that contains the input folder. Symlinks and Windows reparse points are skipped. For cloud-backed folders, make local copies available first.
- While a job runs, the display shows the current stage, PDFs left in that stage and an overall progress percentage and time estimate for the active stage. **Stop** keeps completed copies. Running again checks existing files before copying.
- Locked, broken or missing PDFs and copy errors appear in **Review**. Fix the problem at the source and rerun. A failed PDF may have no output copy.
- **Library** lists the most recent run and supports search, filters, opening PDFs, and exporting filtered results as CSV. Earlier sorted files stay on disk. **Review → File now** lets you enter the subject, academic year, semester, branch and exam type or choose a matching paper. zPYQ remembers this choice for that file at that path while its content is unchanged.

## Recognition and privacy

zPYQ reads filenames, nearby folders and the first page. For example, `QP_Final-Exam_Physics(UNI23PHY301)_Semester III_2024-2025.pdf` in a `Dec 2024` folder is assigned to December 2024. The academic year is recorded separately from the calendar date. Labels such as `QP`, `ANS`, `AK` and `Answer Key` help identify document roles. Pairing considers names, subjects, branches, codes, academic years, dates, exam types, semesters and sets. Ambiguous matches are held for review. Recognition is heuristic and can make mistakes, especially with incomplete names or inconsistent headers.

For scanned papers, install Tesseract with English data and restart the app. **Settings** shows whether it was detected. OCR runs only for sparse, unresolved first pages. Without either OCR engine, the app uses filenames, folders and any readable PDF text. The app checks PATH and common Windows installation locations.

All sorting runs locally. The interface uses a temporary loopback connection. The app stores folder preferences, the latest inventory and corrections under `%LOCALAPPDATA%\zPYQ` on Windows or `~/.local/share/zPYQ` elsewhere. These records include paths and file hashes. The local `ocr.sqlite` cache contains up to 3,500 characters recognized from each scanned first page. To clear it, close the app and its console, then remove only this cache file. Your sorted PDFs and corrections remain in place. No PDF contents or inventory are sent to an online service. The local process exits after the interface has been inactive for several minutes and no job is running.

## Coming from PYQ Vault

This is a fresh implementation focused on sorting. Choose your original input folder once. No database import is required. The new application leaves the old catalog, move history and original PDFs alone. Use a fresh destination for a clean layout. The [previous version](https://github.com/Tanmay7127/zPYQ-S/tree/legacy-v1) remains available for the original move/undo, syllabus profiles, question analysis, Excel workbooks and PDF merging tools.

## Other platforms and tests

On Linux or macOS, install Python 3.10+ with Tk support, then run the following in the extracted folder.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Run the test suite with the environment's Python.

```sh
python -m unittest discover -s tests -v
```

The tests create temporary sample PDFs. The optional OCR test runs when Tesseract is available.
