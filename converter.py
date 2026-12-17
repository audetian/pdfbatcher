from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
try:
    import pymupdf as fitz
except ImportError:
    import fitz  # PyMuPDF fallback
from PySide6.QtCore import QThread, Signal


class PDFError(Exception):
    """Custom exception for user-friendly PDF handling errors."""


@dataclass
class PDFInfo:
    file_path: Path
    filename: str
    page_count: int
    first_page_size_pt: tuple[float, float]


def inspect_pdf(pdf_path: str | Path) -> PDFInfo:
    """Validate a PDF file and return its basic metadata."""
    path = Path(pdf_path)
    if not path.exists() or not path.is_file():
        raise PDFError(f"File not found:\n{path}")
    if path.suffix.lower() != ".pdf":
        raise PDFError("Selected file is not a valid .pdf file.")

    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise PDFError(
            f"Could not open PDF file. It may be corrupted or invalid.\n\nDetails: {exc}"
        ) from exc

    try:
        if doc.needs_pass:
            raise PDFError(
                "This PDF is password-protected. Please remove the password before converting."
            )
        page_count = len(doc)
        if page_count == 0:
            raise PDFError("This PDF contains 0 pages.")
        rect = doc[0].rect
        dims = (rect.width, rect.height)
        return PDFInfo(
            file_path=path,
            filename=path.name,
            page_count=page_count,
            first_page_size_pt=dims,
        )
    finally:
        doc.close()


def calculate_batch_count(total_pages: int, batch_size: int) -> int:
    """Calculate how many batches will be generated for the given page count and batch size."""
    if total_pages <= 0 or batch_size <= 0:
        return 0
    return math.ceil(total_pages / batch_size)


def convert_pdf_to_batches(
    pdf_path: str | Path,
    base_output_dir: str | Path,
    dpi: int = 180,
    output_format: str = "PNG",
    batch_size: int = 20,
    progress_callback=None,
    cancel_check=None,
) -> tuple[int, Path, bool]:
    """
    Sequentially convert each page of a PDF into batched slide images.
    Returns (images_generated, main_output_folder, was_cancelled).
    """
    pdf_path = Path(pdf_path)
    base_output_dir = Path(base_output_dir)
    dpi = int(dpi)
    fmt = output_format.upper().strip()
    batch_size = max(1, int(batch_size))

    main_output_folder = base_output_dir / pdf_path.stem
    try:
        main_output_folder.mkdir(parents=True, exist_ok=True)
    except PermissionError as exc:
        raise PDFError(
            f"Permission denied when creating output folder:\n{main_output_folder}\n\n{exc}"
        ) from exc
    except OSError as exc:
        raise PDFError(
            f"Failed to create output folder:\n{main_output_folder}\n\n{exc}"
        ) from exc

    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        raise PDFError(f"Failed to open PDF:\n{exc}") from exc

    images_generated = 0
    try:
        if doc.needs_pass:
            raise PDFError("This PDF is password-protected and cannot be converted.")

        total_pages = len(doc)
        if total_pages == 0:
            raise PDFError("This PDF has no pages to convert.")

        total_batches = calculate_batch_count(total_pages, batch_size)
        batch_digits = max(2, len(str(total_batches)))
        slide_digits = max(3, len(str(total_pages)))
        ext = "png" if fmt == "PNG" else "jpg"

        for page_idx in range(total_pages):
            if cancel_check is not None and cancel_check():
                return images_generated, main_output_folder, True

            slide_num = page_idx + 1
            batch_num = (page_idx // batch_size) + 1
            batch_name = f"Batch_{batch_num:0{batch_digits}d}"
            batch_dir = main_output_folder / batch_name

            try:
                batch_dir.mkdir(parents=True, exist_ok=True)
            except PermissionError as exc:
                raise PDFError(
                    f"Permission denied creating batch folder:\n{batch_dir}\n\n{exc}"
                ) from exc

            if progress_callback is not None:
                progress_callback(slide_num, total_pages, batch_name)

            page = doc.load_page(page_idx)
            # Render page preserving original aspect ratio and dimensions at requested DPI
            pix = page.get_pixmap(dpi=dpi, alpha=False)

            slide_filename = f"slide_{slide_num:0{slide_digits}d}.{ext}"
            out_file = batch_dir / slide_filename

            try:
                if ext == "jpg":
                    pix.save(str(out_file), output="jpeg", jpg_quality=95)
                else:
                    pix.save(str(out_file), output="png")
            except PermissionError as exc:
                raise PDFError(
                    f"Permission denied writing image file:\n{out_file}\n\n{exc}"
                ) from exc

            del pix
            images_generated += 1

        return images_generated, main_output_folder, False
    finally:
        doc.close()


class ConversionWorker(QThread):
    """Background QThread worker so the GUI remains responsive during conversion."""

    progress_updated = Signal(int, int, str)  # (current_page_1based, total_pages, batch_folder_name)
    conversion_succeeded = Signal(int, str)   # (images_generated, main_output_folder)
    conversion_cancelled = Signal(int, str)   # (images_generated_so_far, main_output_folder)
    conversion_failed = Signal(str)           # (error_message)

    def __init__(
        self,
        pdf_path: Path,
        base_output_dir: Path,
        dpi: int = 180,
        output_format: str = "PNG",
        batch_size: int = 20,
        parent=None,
    ):
        super().__init__(parent)
        self.pdf_path = Path(pdf_path)
        self.base_output_dir = Path(base_output_dir)
        self.dpi = int(dpi)
        self.output_format = output_format.upper().strip()
        self.batch_size = max(1, int(batch_size))
        self._cancel_requested = False

    def request_cancel(self) -> None:
        self._cancel_requested = True

    def run(self) -> None:
        try:
            images_generated, main_output_folder, cancelled = convert_pdf_to_batches(
                pdf_path=self.pdf_path,
                base_output_dir=self.base_output_dir,
                dpi=self.dpi,
                output_format=self.output_format,
                batch_size=self.batch_size,
                progress_callback=lambda cur, tot, bname: self.progress_updated.emit(cur, tot, bname),
                cancel_check=lambda: self._cancel_requested,
            )
            if cancelled:
                self.conversion_cancelled.emit(images_generated, str(main_output_folder))
            else:
                self.conversion_succeeded.emit(images_generated, str(main_output_folder))
        except PDFError as exc:
            self.conversion_failed.emit(str(exc))
        except Exception as exc:
            self.conversion_failed.emit(f"An unexpected error occurred during conversion:\n{exc}")
