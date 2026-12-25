import os
import re
import shutil
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = REPO_ROOT / "storage" / "projects"
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

app = FastAPI(title="Story to Video Studio API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "provider_mode": os.getenv("AI_PROVIDER_MODE", "mock"),
    }


@app.post("/projects/{project_id}/upload")
async def upload_project_file(
    project_id: str,
    file: UploadFile = File(...),
) -> dict[str, str | int]:
    if not SAFE_ID_PATTERN.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project_id.")

    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")

    safe_filename = Path(file.filename).name
    if safe_filename in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    project_dir = (PROJECTS_DIR / project_id).resolve()
    if PROJECTS_DIR.resolve() not in project_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid project path.")

    project_dir.mkdir(parents=True, exist_ok=True)
    destination = project_dir / safe_filename

    try:
        with destination.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    finally:
        await file.close()

    size_bytes = destination.stat().st_size
    relative_path = destination.relative_to(REPO_ROOT).as_posix()

    return {
        "project_id": project_id,
        "filename": safe_filename,
        "path": relative_path,
        "size_bytes": size_bytes,
    }
