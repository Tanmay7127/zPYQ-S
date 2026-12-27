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

## How your copies are sorted

| Destination in your chosen folder | Contents |
| --- | --- |
| `Semester 03/Physics/2025 Dec - Physics - 1 Paper.pdf` | Question paper |
| `Semester 03/Physics/2025 Dec - Physics - 2 Answer key.pdf` | Matched key, beside its paper when sorted by name |
| `Semester unknown/…` | Identified subject and year with no clear semester |
| `Needs review/…` | Unclear metadata or an uncertain key match |
| `Other PDFs/…` | Recognized supporting documents, such as syllabuses |

- The app **keeps the originals**, verifies copied bytes, and never replaces an existing PDF. Allow enough disk space for the sorted copies. A file with identical content at the same planned destination counts as already saved. Different content with the same proposed name gets a numbered filename. A PDF filed under two different subjects can have two copies.
- The output can be a subfolder of the input. It is excluded from the scan. Do not choose a destination that contains the input folder. Symlinks and Windows reparse points are skipped. For cloud-backed folders, make local copies available first.
- While a job runs, the display shows the current stage, PDFs left in that stage and an overall progress percentage and time estimate for the active stage. **Stop** keeps completed copies. Running again checks existing files before copying.
- Locked, broken or missing PDFs and copy errors appear in **Review**. Fix the problem at the source and rerun. A failed PDF may have no output copy.
- **Library** lists the most recent run and supports search, filters, opening PDFs, and exporting filtered results as CSV. Earlier sorted files stay on disk. **Review → File now** lets you enter a subject, year and semester or choose a matching paper. zPYQ remembers this choice for that file at that path while its content is unchanged. The initial review copy stays in place.

## Recognition and privacy

zPYQ reads filenames, nearby folders and the first page. For example, `QP_Final-Exam_Physics(UNI23PHY301)_Semester III_2024-2025.pdf` in a `Dec 2024` folder is assigned to December 2024. Academic-year ranges are ignored when selecting the exam year. Labels such as `QP`, `ANS`, `AK` and `Answer Key` help identify document roles. Pairing considers names, subjects, codes, dates, exam types, semesters and sets. Ambiguous matches are held for review. Recognition is heuristic and can make mistakes, especially with incomplete names or inconsistent headers.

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
