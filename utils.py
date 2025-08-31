from PIL import Image
from io import BytesIO

from fastapi import UploadFile, HTTPException
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas
import mimetypes
import shutil
import tempfile
import subprocess
import pathlib
import os


SUPPORTED_BY_LIBREOFFICE = {
    ".doc", ".docx", ".rtf", ".odt", ".txt",
    ".xls", ".xlsx", ".ods", ".csv",
    ".ppt", ".pptx", ".odp"
}


def image_to_pdf_bytes(img_bytes: bytes) -> bytes:
    with Image.open(BytesIO(img_bytes)) as img:
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        out_buf = BytesIO()
        img.save(out_buf, format="PDF")
        out_buf.seek(0)
        return out_buf.read()

def text_to_pdf_bytes(text_bytes: bytes) -> bytes:
    text = text_bytes.decode("utf-8", errors="replace")
    width, height = A4
    left, top = 50, height - 50

    line_height = 14
    font_size = 10

    buf = BytesIO()
    ctx = canvas.Canvas(buf, pagesize=A4)
    ctx.setFont("Helvetica", font_size)

    row = []
    for raw_row in text.splitlines() or [""]:
        wrapped = simpleSplit(raw_row, "Helvetica", font_size, width - 2 * left)
        row.extend(wrapped if wrapped else [""])

    y = top
    for line in row:
        if y < 50:
            ctx.showPage()
            ctx.setFont("Helvetica", font_size)
            y = top
        ctx.drawString(left, y, line)
        y -= line_height

    ctx.save()
    buf.seek(0)
    return buf.read()

def safe_pdf_reader(pdf_bytes: bytes) -> PdfReader:
    return PdfReader(BytesIO(pdf_bytes))


def ensure_soffice_available():
    # Ищем бинарь soffice/soffice.bin в PATH (на macOS cask кладёт в /Applications/LibreOffice.app/...)
    for cand in ("soffice", "libreoffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if shutil.which(cand):
            return shutil.which(cand) or cand
    raise HTTPException(status_code=500, detail="LibreOffice (soffice) не найден в PATH.")

def convert_with_libreoffice_to_pdf(input_bytes: bytes, src_name: str) -> bytes:
    soffice = ensure_soffice_available()

    # создаём изолированную рабочую папку (так быстрее и безопаснее)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = pathlib.Path(tmpdir)
        # имя файла исходника с расширением
        ext = pathlib.Path(src_name).suffix or ""
        # если расширения нет — попробуем угадать .docx по типу; тут оставим как есть
        src_path = tmpdir_path / f"input{ext}"
        pdf_path = tmpdir_path / "input.pdf"

        src_path.write_bytes(input_bytes)

        # запускаем soffice в headless-режиме
        cmd = [
            soffice,
            "--headless",
            "--nologo",
            "--nofirststartwizard",
            "--convert-to", "pdf",
            "--outdir", str(tmpdir_path),
            str(src_path)
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)

        if proc.returncode != 0 or not pdf_path.exists():
            # иногда LibreOffice отдаёт ошибку в stdout — полезно вернуть часть лога
            msg = (proc.stderr or proc.stdout).decode("utf-8", errors="ignore")
            raise HTTPException(status_code=400, detail=f"LibreOffice не смог конвертировать '{src_name}': {msg[:300]}")

        pdf_bytes = pdf_path.read_bytes()
        try:
            _ = safe_pdf_reader(pdf_bytes)
        except Exception:
            raise HTTPException(status_code=400, detail=f"'{src_name}' → PDF создан, но повреждён.")
        return pdf_bytes


def convert_one_file(file: UploadFile) -> bytes:
    data = file.file.read()
    filename = file.filename
    content_type = file.content_type or mimetypes.guess_type(filename or "")[0] or ""
    ext = pathlib.Path(filename).suffix.lower()

    if content_type.startswith("image/"):
        return image_to_pdf_bytes(data)

    if content_type == "text/plain":
        return text_to_pdf_bytes(data)

    if ext in SUPPORTED_BY_LIBREOFFICE:
        try:
            return convert_with_libreoffice_to_pdf(data, filename)
        except Exception:
            raise HTTPException(status_code=400, defail=f"{file.filename}: повреждённый PDF.")

    raise HTTPException(status_code=415,detail=f"{file.filename}: не поддерживается")