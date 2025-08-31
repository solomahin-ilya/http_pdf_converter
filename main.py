from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from typing import List
from pypdf import PdfWriter
from starlette.middleware.cors import CORSMiddleware

from utils import safe_pdf_reader, convert_one_file
import uvicorn
import os

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def hello():
    return {"Hello World": "hello world"}

@app.get

@app.get("/download")
async def download_file():
    file_path = "files/report.txt"
    return FileResponse(path=file_path, media_type="text/plain", filename="report1.txt")


@app.get("/upload")
async def upload_file(files: List[UploadFile] = File(...)):
    files_info = []
    for file in files:
        content = await file.read()
        files_info.append({file})

@app.post("/convert")
async def convert(files: List[UploadFile] = File(...), merge: bool = False):
    if not files:
        raise HTTPException(status_code=400, detail="Нужен хотя бы один файл")

    converted = []
    for f in files:
        pdf_bytes = await _convert_async(f)
        safe_name = (f.filename or "file").rsplit("/", 1)[-1]
        base, _ = os.path.splitext(safe_name)
        name_with_ext = f"{base or "file"}.pdf"
        converted.append((name_with_ext, pdf_bytes))

    if merge:
        writer = PdfWriter()
        for name, pdf_bytes in converted:
            try:
                reader = safe_pdf_reader(pdf_bytes)
                for page in reader.pages:
                    writer.add_page(page)
            except Exception:
                raise HTTPException(status_code=400, detail=f"{name}: нельзя объединить (невалидный PDF)")
        out = BytesIO()
        writer.write(out)
        out.seek(0)
        return StreamingResponse(out, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={name_with_ext}"})

    zip_buf = BytesIO()
    with ZipFile(zip_buf, "w", compression=ZIP_DEFLATED) as z:
        for name, pdf_bytes in converted:
            z.writestr(name, pdf_bytes)
    zip_buf.seek(0)

    return StreamingResponse(zip_buf, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename={name_with_ext}"})


async def _convert_async(f: UploadFile) -> bytes:
    return convert_one_file(f)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
