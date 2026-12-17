from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QDragEnterEvent, QDropEvent, QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from converter import (
    ConversionWorker,
    PDFError,
    PDFInfo,
    calculate_batch_count,
    inspect_pdf,
)

DPI_OPTIONS = [120, 150, 180, 220, 250, 300]
FORMAT_OPTIONS = ["PNG", "JPG"]


class DropAreaFrame(QFrame):
    """Large drag-and-drop area with a Browse PDF button."""

    def __init__(self, on_pdf_selected, parent=None):
        super().__init__(parent)
        self.on_pdf_selected = on_pdf_selected
        self.setAcceptDrops(True)
        self.setObjectName("dropArea")
        self.setMinimumHeight(145)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(8)

        self.title_label = QLabel("Drag & Drop a Lecture PDF Here")
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setStyleSheet("color: #0f172a;")

        self.subtitle_label = QLabel("or click below to browse your computer")
        self.subtitle_label.setAlignment(Qt.AlignCenter)
        self.subtitle_label.setStyleSheet("color: #475569;")

        self.browse_btn = QPushButton("Browse PDF…")
        self.browse_btn.setFixedWidth(160)
        self.browse_btn.setMinimumHeight(34)
        self.browse_btn.setCursor(Qt.PointingHandCursor)

        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)
        layout.addSpacing(4)
        layout.addWidget(self.browse_btn, alignment=Qt.AlignCenter)

        self._set_highlight(False)

    def _set_highlight(self, active: bool) -> None:
        if active:
            self.setStyleSheet(
                "#dropArea {"
                "  border: 2px dashed #2563eb;"
                "  border-radius: 10px;"
                "  background-color: #eff6ff;"
                "}"
            )
        else:
            self.setStyleSheet(
                "#dropArea {"
                "  border: 2px dashed #cbd5e1;"
                "  border-radius: 10px;"
                "  background-color: #f8fafc;"
                "}"
            )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile():
                self._set_highlight(True)
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_highlight(False)
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            local_path = urls[0].toLocalFile()
            self.on_pdf_selected(local_path)
            event.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF-to-Images Batch Converter")
        self.setMinimumWidth(600)

        self.settings = QSettings("LectureTools", "PDFBatchConverter")
        self.pdf_info: PDFInfo | None = None
        self.worker: ConversionWorker | None = None
        self.last_generated_folder: Path | None = None

        self._build_ui()
        self._load_settings()
        self._update_batch_preview()

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(20, 20, 20, 20)
        root_layout.setSpacing(14)

        # 1. Drag & drop area
        self.drop_area = DropAreaFrame(on_pdf_selected=self.load_pdf)
        self.drop_area.browse_btn.clicked.connect(self.browse_pdf)
        root_layout.addWidget(self.drop_area)

        # 2. PDF File Summary Box
        info_group = QGroupBox("Selected PDF")
        info_layout = QFormLayout(info_group)
        info_layout.setLabelAlignment(Qt.AlignRight)

        self.filename_label = QLabel("No PDF selected")
        self.filename_label.setStyleSheet("font-weight: 600;")
        self.filename_label.setWordWrap(True)

        self.page_count_label = QLabel("—")
        self.batch_preview_label = QLabel("—")
        self.batch_preview_label.setStyleSheet("font-weight: 600; color: #3b82f6;")

        info_layout.addRow("File:", self.filename_label)
        info_layout.addRow("Total Pages:", self.page_count_label)
        info_layout.addRow("Planned Batches:", self.batch_preview_label)
        root_layout.addWidget(info_group)

        # 3. Conversion & Batch Settings
        settings_group = QGroupBox("Conversion && Batch Settings")
        settings_layout = QFormLayout(settings_group)
        settings_layout.setLabelAlignment(Qt.AlignRight)

        self.dpi_combo = QComboBox()
        for dpi in DPI_OPTIONS:
            label = f"{dpi} DPI (Default)" if dpi == 180 else f"{dpi} DPI"
            self.dpi_combo.addItem(label, dpi)
        self.dpi_combo.currentIndexChanged.connect(self._save_settings)

        self.format_combo = QComboBox()
        for fmt in FORMAT_OPTIONS:
            self.format_combo.addItem(fmt, fmt)
        self.format_combo.currentIndexChanged.connect(self._save_settings)

        self.batch_spin = QSpinBox()
        self.batch_spin.setRange(1, 9999)
        self.batch_spin.setValue(20)
        self.batch_spin.setSuffix(" slides / batch")
        self.batch_spin.valueChanged.connect(self._on_batch_size_changed)

        out_dir_row = QHBoxLayout()
        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setPlaceholderText("Select output directory…")
        self.output_dir_edit.editingFinished.connect(self._save_settings)

        self.browse_out_btn = QPushButton("Browse…")
        self.browse_out_btn.clicked.connect(self.browse_output_dir)
        out_dir_row.addWidget(self.output_dir_edit, stretch=1)
        out_dir_row.addWidget(self.browse_out_btn)

        settings_layout.addRow("Resolution (DPI):", self.dpi_combo)
        settings_layout.addRow("Output Format:", self.format_combo)
        settings_layout.addRow("Batch Size:", self.batch_spin)
        settings_layout.addRow("Output Directory:", out_dir_row)
        root_layout.addWidget(settings_group)

        # 4. Primary Action Buttons (Convert / Cancel)
        action_row = QHBoxLayout()
        self.convert_btn = QPushButton("Convert PDF to Batched Images")
        self.convert_btn.setMinimumHeight(42)
        self.convert_btn.setEnabled(False)
        self.convert_btn.setCursor(Qt.PointingHandCursor)
        self.convert_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: #2563eb; color: white; font-weight: bold; font-size: 14px;"
            "  border-radius: 6px; padding: 8px 16px;"
            "}"
            "QPushButton:disabled { background-color: #94a3b8; color: #f1f5f9; }"
            "QPushButton:hover:!disabled { background-color: #1d4ed8; }"
        )
        self.convert_btn.clicked.connect(self.start_conversion)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setMinimumHeight(42)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_conversion)

        action_row.addWidget(self.convert_btn, stretch=3)
        action_row.addWidget(self.cancel_btn, stretch=1)
        root_layout.addLayout(action_row)

        # 5. Progress & Status Area
        progress_group = QGroupBox("Progress")
        progress_layout = QVBoxLayout(progress_group)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)

        self.status_label = QLabel("Ready. Drag & drop or browse a PDF file to begin.")
        self.status_label.setWordWrap(True)

        self.open_folder_btn = QPushButton("Open Output Folder in Windows Explorer")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self.open_output_folder)

        progress_layout.addWidget(self.progress_bar)
        progress_layout.addWidget(self.status_label)
        progress_layout.addWidget(self.open_folder_btn, alignment=Qt.AlignRight)
        root_layout.addWidget(progress_group)

    def _safe_int_setting(self, key: str, default: int) -> int:
        try:
            return int(self.settings.value(key, default))
        except (TypeError, ValueError):
            return default

    def _load_settings(self) -> None:
        saved_dpi = self._safe_int_setting("dpi", 180)
        dpi_idx = self.dpi_combo.findData(saved_dpi)
        self.dpi_combo.setCurrentIndex(dpi_idx if dpi_idx >= 0 else 2)

        saved_fmt = str(self.settings.value("format", "PNG")).upper()
        fmt_idx = self.format_combo.findData(saved_fmt)
        self.format_combo.setCurrentIndex(fmt_idx if fmt_idx >= 0 else 0)

        saved_batch = self._safe_int_setting("batch_size", 20)
        self.batch_spin.setValue(max(1, saved_batch))

        default_out = str(Path.cwd() / "output")
        saved_out = str(self.settings.value("output_dir", default_out))
        self.output_dir_edit.setText(saved_out)

    def _save_settings(self) -> None:
        self.settings.setValue("dpi", self.dpi_combo.currentData())
        self.settings.setValue("format", self.format_combo.currentData())
        self.settings.setValue("batch_size", self.batch_spin.value())
        self.settings.setValue("output_dir", self.output_dir_edit.text().strip())

    def _on_batch_size_changed(self) -> None:
        self._save_settings()
        self._update_batch_preview()

    def _update_batch_preview(self) -> None:
        if not self.pdf_info:
            self.batch_preview_label.setText("—")
            return
        batch_size = self.batch_spin.value()
        total_batches = calculate_batch_count(self.pdf_info.page_count, batch_size)
        batch_digits = max(2, len(str(total_batches)))
        last_batch = f"Batch_{total_batches:0{batch_digits}d}"
        self.batch_preview_label.setText(
            f"{total_batches} batch{'es' if total_batches != 1 else ''} "
            f"(Batch_{1:0{batch_digits}d} … {last_batch}, {batch_size} slides/batch)"
        )

    def browse_pdf(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Lecture PDF",
            "",
            "PDF Files (*.pdf);;All Files (*.*)",
        )
        if file_path:
            self.load_pdf(file_path)

    def load_pdf(self, file_path: str) -> None:
        try:
            info = inspect_pdf(file_path)
        except PDFError as err:
            QMessageBox.warning(self, "Invalid PDF", str(err))
            return

        self.pdf_info = info
        self.filename_label.setText(f"{info.filename}  ({info.file_path})")
        self.page_count_label.setText(f"{info.page_count} pages")
        self._update_batch_preview()

        if not self.output_dir_edit.text().strip():
            self.output_dir_edit.setText(str(info.file_path.parent))

        self.convert_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.status_label.setText(
            f"Loaded '{info.filename}' ({info.page_count} pages). Ready to convert."
        )

    def browse_output_dir(self) -> None:
        current_dir = self.output_dir_edit.text().strip() or str(Path.cwd())
        chosen = QFileDialog.getExistingDirectory(self, "Select Output Directory", current_dir)
        if chosen:
            self.output_dir_edit.setText(chosen)
            self._save_settings()

    def start_conversion(self) -> None:
        if not self.pdf_info:
            return

        base_out_text = self.output_dir_edit.text().strip()
        if not base_out_text:
            QMessageBox.warning(
                self, "Missing Output Directory", "Please select an output directory."
            )
            return

        base_out_dir = Path(base_out_text)
        target_pdf_folder = base_out_dir / self.pdf_info.file_path.stem

        # Warn before overwriting an existing non-empty output folder
        if target_pdf_folder.exists() and any(target_pdf_folder.iterdir()):
            reply = QMessageBox.question(
                self,
                "Output Folder Already Exists",
                f"The output folder already exists and contains files:\n\n"
                f"{target_pdf_folder}\n\n"
                "Do you want to overwrite it with the new conversion?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
            try:
                shutil.rmtree(target_pdf_folder)
            except Exception as exc:
                QMessageBox.critical(
                    self,
                    "Cannot Clear Existing Folder",
                    f"Could not remove existing files in:\n{target_pdf_folder}\n\n{exc}",
                )
                return

        self._save_settings()
        self._set_ui_busy(True)

        dpi = int(self.dpi_combo.currentData())
        fmt = str(self.format_combo.currentData())
        batch_size = int(self.batch_spin.value())

        self.progress_bar.setRange(0, self.pdf_info.page_count)
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting conversion…")

        self.worker = ConversionWorker(
            pdf_path=self.pdf_info.file_path,
            base_output_dir=base_out_dir,
            dpi=dpi,
            output_format=fmt,
            batch_size=batch_size,
            parent=self,
        )
        self.worker.progress_updated.connect(self._on_progress_updated)
        self.worker.conversion_succeeded.connect(self._on_conversion_succeeded)
        self.worker.conversion_cancelled.connect(self._on_conversion_cancelled)
        self.worker.conversion_failed.connect(self._on_conversion_failed)
        self.worker.start()

    def cancel_conversion(self) -> None:
        if self.worker and self.worker.isRunning():
            self.status_label.setText("Cancelling conversion after current page…")
            self.cancel_btn.setEnabled(False)
            self.worker.request_cancel()

    def _on_progress_updated(self, current_page: int, total_pages: int, batch_name: str) -> None:
        self.progress_bar.setValue(current_page)
        slide_digits = max(3, len(str(total_pages)))
        self.status_label.setText(
            f"Processing page {current_page} of {total_pages}  →  "
            f"{batch_name}/slide_{current_page:0{slide_digits}d}"
        )

    def _on_conversion_succeeded(self, images_count: int, output_folder: str) -> None:
        self._set_ui_busy(False)
        self.last_generated_folder = Path(output_folder)
        self.open_folder_btn.setEnabled(True)
        total_batches = calculate_batch_count(images_count, self.batch_spin.value())
        msg = (
            f"Conversion complete! Generated {images_count} images across "
            f"{total_batches} batch folder(s) in:\n{output_folder}"
        )
        self.status_label.setText(msg)
        QMessageBox.information(self, "Conversion Complete", msg)

    def _on_conversion_cancelled(self, images_count: int, output_folder: str) -> None:
        self._set_ui_busy(False)
        self.last_generated_folder = Path(output_folder)
        self.open_folder_btn.setEnabled(images_count > 0)
        self.status_label.setText(
            f"Conversion cancelled. {images_count} image(s) saved in:\n{output_folder}"
        )

    def _on_conversion_failed(self, error_message: str) -> None:
        self._set_ui_busy(False)
        self.status_label.setText(f"Error: {error_message}")
        QMessageBox.critical(self, "Conversion Failed", error_message)

    def _set_ui_busy(self, busy: bool) -> None:
        self.drop_area.setEnabled(not busy)
        self.dpi_combo.setEnabled(not busy)
        self.format_combo.setEnabled(not busy)
        self.batch_spin.setEnabled(not busy)
        self.output_dir_edit.setEnabled(not busy)
        self.browse_out_btn.setEnabled(not busy)
        self.convert_btn.setEnabled(not busy and self.pdf_info is not None)
        self.cancel_btn.setEnabled(busy)

    def open_output_folder(self) -> None:
        if self.last_generated_folder and self.last_generated_folder.exists():
            if sys.platform.startswith("win"):
                os.startfile(str(self.last_generated_folder))
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_generated_folder)))

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.request_cancel()
            self.worker.wait(3000)
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
