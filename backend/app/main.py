import os
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.models.database import (
    get_project,
    init_db,
    list_projects,
    list_scenes,
    replace_scenes,
    upsert_project,
)
from app.services.scene_splitter import split_story_into_scenes

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = REPO_ROOT / "storage" / "projects"
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
STORY_EXTENSIONS = {".txt", ".md"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Story to Video Studio API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ProjectCreateRequest(BaseModel):
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    style: str = "anime"


class SplitStoryRequest(BaseModel):
    filename: str | None = None


def _validate_project_id(project_id: str) -> str:
    if not SAFE_ID_PATTERN.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project_id.")
    return project_id


def _validate_filename(filename: str) -> str:
    if not filename:
        raise HTTPException(status_code=400, detail="Filename must not be empty.")
    safe_filename = Path(filename).name
    if safe_filename != filename or safe_filename in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    return safe_filename


def _resolve_project_dir(project_id: str) -> Path:
    _validate_project_id(project_id)
    base_dir = PROJECTS_DIR.resolve()
    project_dir = (base_dir / project_id).resolve()
    if base_dir not in project_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid project path.")
    return project_dir


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "provider_mode": os.getenv("AI_PROVIDER_MODE", "mock"),
    }


@app.post("/projects", status_code=201)
async def create_project(payload: ProjectCreateRequest) -> dict[str, Any]:
    project_id = _validate_project_id(payload.project_id.strip())
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Project title must not be empty.")
    style = payload.style.strip() or "anime"
    return upsert_project(project_id=project_id, title=title, style=style)


@app.get("/projects")
async def get_projects() -> list[dict[str, Any]]:
    return list_projects()


@app.post("/projects/{project_id}/upload")
async def upload_project_file(
    project_id: str,
    file: UploadFile = File(...),
) -> dict[str, str | int]:
    project_dir = _resolve_project_dir(project_id)

    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")

    safe_filename = Path(file.filename).name
    if safe_filename in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    project_dir.mkdir(parents=True, exist_ok=True)
    destination = (project_dir / safe_filename).resolve()
    if project_dir not in destination.parents:
        raise HTTPException(status_code=400, detail="Invalid file path.")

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


@app.post("/projects/{project_id}/split")
async def split_project_story(
    project_id: str,
    payload: SplitStoryRequest | None = Body(default=None),
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found. Create it with POST /projects first.",
        )

    if not project_dir.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No uploaded files found for project '{project_id}'.",
        )

    requested_filename = payload.filename.strip() if payload and payload.filename else None
    if requested_filename:
        safe_filename = _validate_filename(requested_filename)
        if Path(safe_filename).suffix.lower() not in STORY_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail="Only .txt and .md files can be split into scenes.",
            )
        target_file = (project_dir / safe_filename).resolve()
        if project_dir not in target_file.parents or not target_file.is_file():
            raise HTTPException(
                status_code=404,
                detail=f"Story file '{safe_filename}' not found in project '{project_id}'.",
            )
    else:
        candidates = [
            p
            for p in project_dir.iterdir()
            if p.is_file() and p.suffix.lower() in STORY_EXTENSIONS
        ]
        if not candidates:
            raise HTTPException(
                status_code=404,
                detail=f"No .txt or .md story files found for project '{project_id}'.",
            )
        target_file = max(candidates, key=lambda p: p.stat().st_mtime)

    try:
        story_text = target_file.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to decode '{target_file.name}' as UTF-8 text.",
        ) from exc

    generated_scenes = split_story_into_scenes(
        story_text,
        style=project.get("style") or "anime",
    )
    saved_scenes = replace_scenes(project_id, generated_scenes)

    return {
        "project_id": project_id,
        "filename": target_file.name,
        "scene_count": len(saved_scenes),
        "scenes": saved_scenes,
    }


@app.get("/projects/{project_id}/scenes")
async def get_project_scenes(project_id: str) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )
    return list_scenes(project_id)
