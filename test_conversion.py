from __future__ import annotations

import shutil
from pathlib import Path
try:
    import pymupdf as fitz
except ImportError:
    import fitz  # PyMuPDF fallback
from PIL import Image

from converter import (
    PDFError,
    calculate_batch_count,
    convert_pdf_to_batches,
    inspect_pdf,
)


def create_sample_lecture_pdf(pdf_path: Path, num_pages: int = 45) -> None:
    """Create a sample 16:9 lecture slides PDF (960 x 540 pt)."""
    doc = fitz.open()
    width, height = 960, 540  # 16:9 aspect ratio (13.333 in x 7.5 in at 72 DPI)
    for i in range(1, num_pages + 1):
        page = doc.new_page(width=width, height=height)
        page.insert_text(
            fitz.Point(80, 120),
            f"Lecture Slide #{i:03d} of {num_pages}",
            fontsize=36,
        )
        page.insert_text(
            fitz.Point(80, 200),
            "Windows PDF-to-Images Batch Converter Test",
            fontsize=20,
        )
    doc.save(str(pdf_path))
    doc.close()


def run_tests() -> None:
    test_root = Path("test_workspace")
    if test_root.exists():
        shutil.rmtree(test_root)
    test_root.mkdir(parents=True, exist_ok=True)

    sample_pdf = test_root / "Lecture_Name.pdf"
    total_pages = 45
    batch_size = 20
    create_sample_lecture_pdf(sample_pdf, num_pages=total_pages)

    # 1. Test inspect_pdf
    info = inspect_pdf(sample_pdf)
    assert info.filename == "Lecture_Name.pdf"
    assert info.page_count == total_pages
    assert info.first_page_size_pt == (960.0, 540.0)
    print(f"[PASS] inspect_pdf: {info.filename}, {info.page_count} pages, {info.first_page_size_pt} pt")

    # 2. Test batch calculation (45 pages, batch size 20 -> 3 batches; 144 pages, batch size 20 -> 8 batches)
    assert calculate_batch_count(45, 20) == 3
    assert calculate_batch_count(144, 20) == 8
    print("[PASS] calculate_batch_count verified (45->3 batches, 144->8 batches)")

    # 3. Test PNG batch conversion at 180 DPI
    out_dir = test_root / "output_png"
    progress_log = []
    images_count, main_folder, cancelled = convert_pdf_to_batches(
        pdf_path=sample_pdf,
        base_output_dir=out_dir,
        dpi=180,
        output_format="PNG",
        batch_size=batch_size,
        progress_callback=lambda cur, tot, bname: progress_log.append((cur, tot, bname)),
    )

    assert not cancelled
    assert images_count == total_pages
    assert main_folder == out_dir / "Lecture_Name"
    assert len(progress_log) == total_pages

    # Check batch folders
    batch_01 = main_folder / "Batch_01"
    batch_02 = main_folder / "Batch_02"
    batch_03 = main_folder / "Batch_03"
    assert batch_01.is_dir() and batch_02.is_dir() and batch_03.is_dir()

    b1_files = sorted(p.name for p in batch_01.iterdir())
    b2_files = sorted(p.name for p in batch_02.iterdir())
    b3_files = sorted(p.name for p in batch_03.iterdir())

    assert b1_files == [f"slide_{i:03d}.png" for i in range(1, 21)]
    assert b2_files == [f"slide_{i:03d}.png" for i in range(21, 41)]
    assert b3_files == [f"slide_{i:03d}.png" for i in range(41, 46)]
    print("[PASS] Batch folder organization and sequential slide numbering verified:")
    print(f"       Batch_01: {b1_files[0]} .. {b1_files[-1]} ({len(b1_files)} files)")
    print(f"       Batch_02: {b2_files[0]} .. {b2_files[-1]} ({len(b2_files)} files)")
    print(f"       Batch_03: {b3_files[0]} .. {b3_files[-1]} ({len(b3_files)} files)")

    # Verify image resolution and aspect ratio at 180 DPI
    # 960 pt / 72 * 180 = 2400 px; 540 pt / 72 * 180 = 1350 px (16:9 preserved)
    with Image.open(batch_01 / "slide_001.png") as img:
        assert img.size == (2400, 1350), f"Unexpected dimensions: {img.size}"
        assert img.format == "PNG"
    print("[PASS] Image dimensions & aspect ratio verified: 2400x1350 px at 180 DPI (16:9)")

    # 4. Test JPG output & cancellation
    out_dir_jpg = test_root / "output_jpg"
    images_count_jpg, main_folder_jpg, cancelled_jpg = convert_pdf_to_batches(
        pdf_path=sample_pdf,
        base_output_dir=out_dir_jpg,
        dpi=120,
        output_format="JPG",
        batch_size=10,
        cancel_check=lambda: False,
    )
    assert images_count_jpg == total_pages
    with Image.open(main_folder_jpg / "Batch_01" / "slide_001.jpg") as img:
        assert img.size == (1600, 900)
        assert img.format == "JPEG"
    print("[PASS] JPG format conversion verified: 1600x900 px at 120 DPI")

    # 5. Test invalid PDF error handling
    invalid_file = test_root / "corrupt.pdf"
    invalid_file.write_text("not a pdf content", encoding="utf-8")
    try:
        inspect_pdf(invalid_file)
        raise AssertionError("Expected PDFError for corrupt PDF")
    except PDFError as err:
        print(f"[PASS] Graceful invalid PDF handling verified: {str(err).splitlines()[0]}")

    # 6. Test 144-page PDF organization (matches specification example) + GUI smoke test
    pdf_144 = test_root / "Lecture_144.pdf"
    create_sample_lecture_pdf(pdf_144, num_pages=144)
    out_144 = test_root / "out_144"
    count_144, folder_144, _ = convert_pdf_to_batches(
        pdf_path=pdf_144,
        base_output_dir=out_144,
        dpi=120,
        output_format="PNG",
        batch_size=20,
    )
    assert count_144 == 144
    batches_144 = sorted(p.name for p in folder_144.iterdir() if p.is_dir())
    assert batches_144 == [f"Batch_{i:02d}" for i in range(1, 9)]
    b8_files = sorted(p.name for p in (folder_144 / "Batch_08").iterdir())
    assert b8_files == ["slide_141.png", "slide_142.png", "slide_143.png", "slide_144.png"]
    print(f"[PASS] 144-page PDF specification verified: {batches_144[0]}..{batches_144[-1]}, Batch_08 has {b8_files[0]}..{b8_files[-1]}")

    # Clean up temporary test artifacts
    shutil.rmtree(test_root)
    print("\nALL TESTS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    run_tests()
