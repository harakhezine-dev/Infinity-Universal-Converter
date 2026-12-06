"""Runtime smoke checks executed by the frozen Windows application."""

from __future__ import annotations

import tempfile
import traceback
import zipfile
from pathlib import Path


def run() -> int:
    """Verify Qt, image conversion and PDFium from the packaged executable."""
    from PIL import Image
    from PySide6.QtWidgets import QApplication
    from pypdf import PdfWriter

    from app.core.settings import AppSettings
    from app.engines.base import ConversionRequest
    from app.engines.builtin import create_default_engine_registry
    from app.services.conversion_service import ConversionService
    from app.ui.application import create_application
    from app.ui.main_window import MainWindow

    application: QApplication | None = None
    window: MainWindow | None = None

    try:
        application = create_application(["IUC", "--smoke-test"])
        if application.windowIcon().isNull():
            raise RuntimeError("The bundled application icon could not be loaded")

        window = MainWindow(AppSettings())
        window.show()
        application.processEvents()

        with tempfile.TemporaryDirectory(prefix="iuc-package-smoke-") as temp:
            folder = Path(temp)

            image_source = folder / "source.png"
            image_output = folder / "converted.jpg"
            with Image.new("RGB", (8, 8), color=(12, 120, 210)) as image:
                image.save(image_source, format="PNG")

            service = ConversionService(create_default_engine_registry())
            image_result = service.convert(
                ConversionRequest(image_source, image_output)
            )
            if not image_output.is_file() or image_result.bytes_written <= 0:
                raise RuntimeError("Packaged raster conversion did not produce output")
            with Image.open(image_output) as converted:
                if converted.format != "JPEG" or converted.size != (8, 8):
                    raise RuntimeError("Packaged raster output failed verification")

            pdf_source = folder / "source.pdf"
            pdf_output = folder / "rendered.zip"
            writer = PdfWriter()
            writer.add_blank_page(width=72, height=72)
            with pdf_source.open("wb") as stream:
                writer.write(stream)

            pdf_result = service.convert(
                ConversionRequest(
                    pdf_source,
                    pdf_output,
                    options={"operation": "render", "dpi": 72},
                )
            )
            if not pdf_output.is_file() or pdf_result.bytes_written <= 0:
                raise RuntimeError("Packaged PDFium rendering did not produce output")
            with zipfile.ZipFile(pdf_output) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("Packaged PDF render ZIP failed CRC validation")
                if "page-0001.png" not in archive.namelist():
                    raise RuntimeError("Packaged PDF render ZIP is missing its first page")

            # AES-256-R5 verifies that the packaged cryptography provider is
            # available to pypdf and that PDFium can render the decrypted file.
            aes_pdf_source = folder / "aes-source.pdf"
            aes_pdf_output = folder / "aes-rendered.zip"
            aes_writer = PdfWriter()
            aes_writer.add_blank_page(width=72, height=72)
            aes_writer.encrypt(
                "iuc-smoke-password",
                algorithm="AES-256-R5",
            )
            with aes_pdf_source.open("wb") as stream:
                aes_writer.write(stream)

            aes_result = service.convert(
                ConversionRequest(
                    aes_pdf_source,
                    aes_pdf_output,
                    options={
                        "operation": "render",
                        "dpi": 72,
                        "password": "iuc-smoke-password",
                    },
                )
            )
            if not aes_pdf_output.is_file() or aes_result.bytes_written <= 0:
                raise RuntimeError("Packaged AES-encrypted PDF rendering produced no output")
            with zipfile.ZipFile(aes_pdf_output) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("Packaged AES PDF render ZIP failed CRC validation")
                if "page-0001.png" not in archive.namelist():
                    raise RuntimeError("Packaged AES PDF render ZIP is missing its first page")

        window.close()
        application.processEvents()
        return 0
    except Exception:
        error_path = Path(tempfile.gettempdir()) / "IUC-package-smoke-error.log"
        try:
            error_path.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass
        return 1
    finally:
        if window is not None:
            window.close()
        if application is not None:
            application.quit()
