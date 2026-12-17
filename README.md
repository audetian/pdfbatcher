# Windows PDF-to-Images Batch Converter

A lightweight, responsive Windows desktop application that converts PDF lecture slides into individual images (`.png` or `.jpg`) and automatically organizes them into sequential batch folders (`Batch_01`, `Batch_02`, …) ideal for uploading to ChatGPT or study tools.

---

## Screenshots

| App UI (After Conversion) | Batched Output Structure |
|---|---|
| ![App UI](assets/app_complete.png) | ![Batch Output](assets/batch_output_preview.png) |

---

## Features

- **Drag & Drop or File Browser**: Drop a `.pdf` file straight onto the window or click **Browse PDF…**.
- **Automatic Batch Organization**:
  - Creates a main folder named after the PDF (`<PDF_Name>/`).
  - Organizes slides into `Batch_01`, `Batch_02`, `Batch_03`, etc. (default: **20 slides per batch**).
  - Numbers slide images sequentially across the entire PDF (`slide_001.png` through `slide_144.png`) rather than resetting per batch.
- **Resolution & Format Control**:
  - Choose between **120, 150, 180 (default), 220, 250, or 300 DPI**.
  - Choose between **PNG** and **JPG** output while preserving original slide dimensions and aspect ratio.
- **Live Batch Preview & Persistent Preferences**:
  - Shows the total page count and exact number of batches that will be generated before converting.
  - Adjusting the batch size updates the batch count immediately without re-selecting the PDF.
  - Automatically remembers your last-used DPI, format, batch size, and output directory across sessions.
- **Responsive & Safe**:
  - Runs conversion sequentially on a background worker thread (`QThread`) to keep RAM usage low and the UI responsive even on 500+ page PDFs.
  - Includes a **Cancel** button during conversion.
  - Prompts before overwriting an existing non-empty output folder.
  - Handles corrupted, empty, or password-protected PDFs and filesystem permission errors gracefully.
  - Includes an **Open Output Folder in Windows Explorer** button upon completion.

---

## Folder Structure Output Example

For `Lecture_Name.pdf` (144 pages) with batch size `20`:

```text
Lecture_Name/
├── Batch_01/
│   ├── slide_001.png
│   ├── slide_002.png
│   ├── ...
│   └── slide_020.png
├── Batch_02/
│   ├── slide_021.png
│   ├── ...
│   └── slide_040.png
├── ...
└── Batch_08/
    ├── slide_141.png
    ├── ...
    └── slide_144.png
```

---

## Installation & Usage

### Option 1: Double-Click Launcher (Recommended on Windows)
Simply double-click **`run.bat`**.
- If `.venv` is already set up, it launches the app immediately.
- If `.venv` does not exist yet, it automatically creates the virtual environment, installs `requirements.txt`, and launches the application.

### Option 2: Manual Setup via PowerShell / Command Prompt

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\activate

# 2. Install required packages
pip install -r requirements.txt

# 3. Launch the application
python main.py
```

---

## Packaging into a Standalone Windows Executable (`.exe`)

You can bundle the application into a single standalone `.exe` (with no console window) using **PyInstaller**:

```powershell
.\.venv\Scripts\pip install pyinstaller
.\.venv\Scripts\pyinstaller --noconsole --onefile --name "PDFBatchConverter" main.py
```

After packaging completes, your standalone executable will be located at:
```text
dist\PDFBatchConverter.exe
```
