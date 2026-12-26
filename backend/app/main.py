import asyncio
import logging
import math
import mimetypes
import os
import re
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.models.database import (
    add_character,
    append_scene,
    delete_character,
    delete_scene,
    get_character,
    get_project,
    get_scene,
    init_db,
    list_characters,
    list_projects,
    list_scenes,
    replace_scenes,
    update_character,
    update_project_final_video,
    update_scene_audio,
    update_scene_clip,
    update_scene_keyframe,
    upsert_project,
)
from app.providers.audio_provider import (
    DEFAULT_TTS_VOICES,
    EdgeTTSAudioProvider,
    ElevenLabsAudioProvider,
    MockAudioProvider,
    concat_audio_segments,
    list_all_edge_voices,
    parse_dialogue_lines,
    resolve_voice_for_speaker,
    synthesize_voice_preview,
)
from app.providers.image_provider import MockImageProvider
from app.providers.runway_provider import RunwayVideoProvider
from app.services.scene_splitter import split_story_with_ai
from app.services.vision_analyzer import analyze_manhwa_panel
from app.services.video_assembler import (
    assemble_final_video,
    check_ffmpeg_available,
    probe_media_duration,
    render_scene_clip,
)

load_dotenv()

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = REPO_ROOT / "storage" / "projects"
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
STORY_EXTENSIONS = {".txt", ".md"}
KEYFRAME_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
ALLOWED_UPLOAD_EXTENSIONS = {".txt", ".md", ".png", ".jpg", ".jpeg", ".pdf"}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"


def validate_image_bytes(data: bytes, ext: str) -> tuple[bool, str]:
    """Validate non-empty image bytes against PNG/JPEG magic headers."""
    if not data:
        return False, "Uploaded image file is empty (0 bytes)."
    normalized = ext.lower()
    if normalized == ".png":
        if not data.startswith(PNG_MAGIC):
            return False, "Uploaded file is not a valid PNG image (invalid header)."
        return True, ""
    if normalized in {".jpg", ".jpeg"}:
        if not data.startswith(JPEG_MAGIC):
            return False, "Uploaded file is not a valid JPEG image (invalid header)."
        return True, ""
    return False, f"Unsupported image extension: {ext}"


def _remove_superseded_files(
    directory: Path,
    stem: str,
    keep: Path,
    extensions: tuple[str, ...],
) -> None:
    """Remove old sibling files with the same stem and different extension safely."""
    keep_resolved = keep.resolve()
    for ext in extensions:
        candidate = (directory / f"{stem}{ext}").resolve()
        if candidate == keep_resolved or directory not in candidate.parents:
            continue
        if candidate.is_file():
            try:
                candidate.unlink()
            except OSError as exc:
                logger.warning("Could not remove superseded file %s: %s", candidate.name, exc)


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
    # Includes BYOK headers: X-Gemini-Key, X-Groq-Key, X-ElevenLabs-Key, X-Runway-Key.
    allow_headers=["*"],
)


class ProjectCreateRequest(BaseModel):
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    style: str = "anime"


class SplitStoryRequest(BaseModel):
    filename: str | None = None


class VoicePreviewRequest(BaseModel):
    voice_preset: str = Field(..., min_length=1)
    text: str | None = None


class CharacterCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    description: str = ""
    reference_image_path: str | None = None
    voice_preset: str | None = None
    body_type: str | None = None
    height: str | None = None
    hair: str | None = None
    outfit: str | None = None
    art_style: str | None = None


class CharacterUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    reference_image_path: str | None = None
    voice_preset: str | None = None
    body_type: str | None = None
    height: str | None = None
    hair: str | None = None
    outfit: str | None = None
    art_style: str | None = None


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _format_character_summary(char: dict[str, Any]) -> str:
    """Format name, description, and structured visual traits for prompts/vision."""
    name = str(char.get("name") or "").strip()
    if not name:
        return ""
    parts: list[str] = []
    desc = str(char.get("description") or "").strip()
    if desc:
        parts.append(desc)
    for key, label in (
        ("body_type", "build"),
        ("height", "height"),
        ("hair", "hair"),
        ("outfit", "outfit"),
        ("art_style", "style"),
    ):
        val = str(char.get(key) or "").strip()
        if val:
            parts.append(f"{label}: {val}")
    if not parts:
        return name
    return f"{name}: {', '.join(parts)}"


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


@app.get("/system/ffmpeg")
async def ffmpeg_status() -> dict[str, bool]:
    return {
        "ffmpeg_available": check_ffmpeg_available(),
    }


@app.get("/audio/voices")
async def list_tts_voices(
    all: bool = False,
    locale: str | None = None,
) -> dict[str, list[dict[str, str]]]:
    if not all:
        return {
            "voices": DEFAULT_TTS_VOICES,
        }
    voices = await list_all_edge_voices()
    clean_locale = (locale or "").strip().lower()
    if clean_locale:
        voices = [
            v
            for v in voices
            if str(v.get("locale") or "").lower().startswith(clean_locale)
        ]
    return {
        "voices": voices,
    }


@app.post("/audio/preview")
async def preview_tts_voice(payload: VoicePreviewRequest) -> Response:
    voice_preset = payload.voice_preset.strip()
    if not voice_preset:
        raise HTTPException(status_code=400, detail="voice_preset must not be empty.")
    try:
        mp3_bytes = await synthesize_voice_preview(
            voice_preset=voice_preset,
            sample_text=payload.text,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return Response(content=mp3_bytes, media_type="audio/mpeg")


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

    ext = Path(safe_filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file type '{ext or '(none)'}'. "
                "Allowed: .txt, .md, .png, .jpg, .jpeg, .pdf."
            ),
        )

    project_dir.mkdir(parents=True, exist_ok=True)
    destination = (project_dir / safe_filename).resolve()
    if project_dir not in destination.parents:
        raise HTTPException(status_code=400, detail="Invalid file path.")

    try:
        data = await file.read()
    finally:
        await file.close()

    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty (0 bytes).")

    if ext in KEYFRAME_IMAGE_EXTENSIONS:
        ok, reason = validate_image_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)

    with tempfile.NamedTemporaryFile(
        prefix=".upload_",
        suffix=ext,
        dir=str(project_dir),
        delete=False,
    ) as tmp_file:
        tmp_path = Path(tmp_file.name)
        tmp_file.write(data)
    try:
        os.replace(tmp_path, destination)
    except PermissionError as exc:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise HTTPException(
            status_code=409,
            detail=f"Cannot overwrite '{safe_filename}' because it is open in another app.",
        ) from exc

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
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
    x_groq_key: str | None = Header(default=None, alias="X-Groq-Key"),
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

    try:
        generated_scenes, provider_used = await asyncio.to_thread(
            split_story_with_ai,
            story_text,
            style=project.get("style") or "anime",
            gemini_key=x_gemini_key,
            groq_key=x_groq_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    saved_scenes = replace_scenes(project_id, generated_scenes)

    return {
        "project_id": project_id,
        "filename": target_file.name,
        "provider_used": provider_used,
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


@app.delete("/projects/{project_id}/scenes/{scene_number}")
async def remove_project_scene(
    project_id: str,
    scene_number: int,
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")

    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    deleted_scene = delete_scene(project_id=project_id, scene_number=scene_number)
    if deleted_scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )

    # Best-effort removal of scene media files strictly confined inside project_dir.
    repo_root = REPO_ROOT.resolve()
    for field in ("keyframe_path", "audio_path", "clip_path"):
        raw_path = deleted_scene.get(field)
        if not raw_path:
            continue
        try:
            candidate = (repo_root / str(raw_path)).resolve()
            if project_dir in candidate.parents and candidate.is_file():
                candidate.unlink()
        except OSError as exc:
            logger.warning("Failed removing media file '%s' for scene %s: %s", raw_path, scene_number, exc)

    return {
        "deleted": True,
        "scene_number": scene_number,
    }


@app.post("/projects/{project_id}/characters", status_code=201)
async def create_project_character(
    project_id: str,
    payload: CharacterCreateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Character name must not be empty.")
    description = payload.description.strip()
    reference_image_path = (
        payload.reference_image_path.strip()
        if payload.reference_image_path and payload.reference_image_path.strip()
        else None
    )
    voice_preset = (
        payload.voice_preset.strip()
        if payload.voice_preset and payload.voice_preset.strip()
        else None
    )
    return add_character(
        project_id=project_id,
        name=name,
        description=description,
        reference_image_path=reference_image_path,
        voice_preset=voice_preset,
        body_type=_clean_optional_text(payload.body_type),
        height=_clean_optional_text(payload.height),
        hair=_clean_optional_text(payload.hair),
        outfit=_clean_optional_text(payload.outfit),
        art_style=_clean_optional_text(payload.art_style),
    )


@app.patch("/projects/{project_id}/characters/{character_id}")
async def edit_project_character(
    project_id: str,
    character_id: int,
    payload: CharacterUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    existing = get_character(project_id=project_id, character_id=character_id)
    if existing is None:
        raise HTTPException(
            status_code=404,
            detail=f"Character '{character_id}' not found in project '{project_id}'.",
        )

    raw_updates = payload.model_dump(exclude_unset=True)
    cleaned_updates: dict[str, Any] = {}
    for key, value in raw_updates.items():
        if key == "name":
            if value is None or not str(value).strip():
                raise HTTPException(
                    status_code=400,
                    detail="Character name must not be empty.",
                )
            cleaned_updates["name"] = str(value).strip()
        elif key == "description":
            cleaned_updates["description"] = "" if value is None else str(value).strip()
        else:
            cleaned_updates[key] = _clean_optional_text(value)

    updated = update_character(
        project_id=project_id,
        character_id=character_id,
        **cleaned_updates,
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Character '{character_id}' not found in project '{project_id}'.",
        )
    return updated


@app.post("/projects/{project_id}/characters/{character_id}/reference/upload")
async def upload_character_reference(
    project_id: str,
    character_id: int,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        project = get_project(project_id)
        if project is None:
            raise HTTPException(
                status_code=404,
                detail=f"Project '{project_id}' not found.",
            )

        existing = get_character(project_id=project_id, character_id=character_id)
        if existing is None:
            raise HTTPException(
                status_code=404,
                detail=f"Character '{character_id}' not found in project '{project_id}'.",
            )

        if not file.filename:
            raise HTTPException(
                status_code=400,
                detail="Uploaded reference image must have a filename.",
            )

        safe_upload_name = Path(file.filename).name
        ext = Path(safe_upload_name).suffix.lower()
        if ext not in KEYFRAME_IMAGE_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail="Only .png, .jpg, and .jpeg character reference images are allowed.",
            )

        data = await file.read()
        is_valid, reason = validate_image_bytes(data, ext)
        if not is_valid:
            raise HTTPException(status_code=400, detail=reason)

        chars_dir = (project_dir / "characters").resolve()
        if project_dir not in chars_dir.parents:
            raise HTTPException(status_code=400, detail="Invalid characters path.")
        chars_dir.mkdir(parents=True, exist_ok=True)

        output_file = (chars_dir / f"char_{character_id}{ext}").resolve()
        if chars_dir not in output_file.parents:
            raise HTTPException(status_code=400, detail="Invalid reference output path.")

        with tempfile.NamedTemporaryFile(
            prefix=".char_ref_",
            suffix=ext,
            dir=str(chars_dir),
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(data)
        try:
            os.replace(tmp_path, output_file)
        except PermissionError as exc:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise HTTPException(
                status_code=409,
                detail=f"Cannot overwrite '{output_file.name}' because it is open in another app.",
            ) from exc

        _remove_superseded_files(
            chars_dir,
            f"char_{character_id}",
            output_file,
            (".png", ".jpg", ".jpeg"),
        )

        relative_path = output_file.relative_to(REPO_ROOT).as_posix()
        updated = update_character(
            project_id=project_id,
            character_id=character_id,
            reference_image_path=relative_path,
        )
        if updated is None:
            raise HTTPException(
                status_code=404,
                detail=f"Character '{character_id}' not found in project '{project_id}'.",
            )
        return updated
    finally:
        await file.close()


@app.get("/projects/{project_id}/characters/references/{filename}")
async def get_character_reference(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)

    chars_dir = (project_dir / "characters").resolve()
    if project_dir not in chars_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid characters path.")

    target_file = (chars_dir / safe_filename).resolve()
    if chars_dir not in target_file.parents or not target_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Reference image '{safe_filename}' not found in project '{project_id}'.",
        )

    guessed, _ = mimetypes.guess_type(str(target_file))
    media_type = guessed or "application/octet-stream"
    return FileResponse(target_file, media_type=media_type)


@app.get("/projects/{project_id}/characters")
async def get_project_characters(project_id: str) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )
    return list_characters(project_id)


@app.delete("/projects/{project_id}/characters/{character_id}")
async def remove_project_character(
    project_id: str,
    character_id: int,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )
    deleted = delete_character(project_id=project_id, character_id=character_id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=f"Character '{character_id}' not found in project '{project_id}'.",
        )
    return {
        "deleted": True,
        "project_id": project_id,
        "character_id": character_id,
    }


@app.post("/projects/{project_id}/scenes/{scene_number}/keyframe")
async def generate_scene_keyframe(
    project_id: str,
    scene_number: int,
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")

    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    scene = get_scene(project_id=project_id, scene_number=scene_number)
    if scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )

    characters = list_characters(project_id)
    character_descriptions = [
        summary
        for c in characters
        if (summary := _format_character_summary(c))
    ]

    keyframes_dir = (project_dir / "keyframes").resolve()
    if project_dir not in keyframes_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid keyframes path.")
    keyframes_dir.mkdir(parents=True, exist_ok=True)

    preferred_ext = ".png" if check_ffmpeg_available() else ".svg"
    output_file = (keyframes_dir / f"scene_{scene_number}{preferred_ext}").resolve()
    if keyframes_dir not in output_file.parents:
        raise HTTPException(status_code=400, detail="Invalid keyframe output path.")

    provider = MockImageProvider()
    actual_path_str = await asyncio.to_thread(
        provider.generate_keyframe,
        prompt=scene.get("visual_prompt") or scene.get("title") or f"Scene {scene_number}",
        output_path=str(output_file),
        character_descriptions=character_descriptions,
        style_label=str(project.get("style") or "ANIME"),
    )
    actual_file = Path(actual_path_str).resolve()
    if keyframes_dir not in actual_file.parents:
        raise HTTPException(status_code=400, detail="Invalid keyframe output path.")

    _remove_superseded_files(
        keyframes_dir,
        f"scene_{scene_number}",
        actual_file,
        (".png", ".jpg", ".jpeg", ".svg"),
    )

    relative_keyframe_path = actual_file.relative_to(REPO_ROOT).as_posix()
    updated = update_scene_keyframe(
        project_id=project_id,
        scene_number=scene_number,
        keyframe_path=relative_keyframe_path,
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    return updated


@app.get("/projects/{project_id}/keyframes/{filename}")
async def get_project_keyframe(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)

    keyframes_dir = (project_dir / "keyframes").resolve()
    if project_dir not in keyframes_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid keyframes path.")

    target_file = (keyframes_dir / safe_filename).resolve()
    if keyframes_dir not in target_file.parents or not target_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Keyframe '{safe_filename}' not found in project '{project_id}'.",
        )

    if target_file.suffix.lower() == ".svg":
        media_type = "image/svg+xml"
    else:
        guessed, _ = mimetypes.guess_type(str(target_file))
        media_type = guessed or "application/octet-stream"

    return FileResponse(target_file, media_type=media_type)


@app.post("/projects/{project_id}/scenes/{scene_number}/render")
async def render_project_scene_clip(
    project_id: str,
    scene_number: int,
    x_runway_key: str | None = Header(default=None, alias="X-Runway-Key"),
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")

    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    scene = get_scene(project_id=project_id, scene_number=scene_number)
    if scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )

    raw_keyframe = scene.get("keyframe_path")
    if not raw_keyframe:
        raise HTTPException(
            status_code=400,
            detail=f"Scene {scene_number} does not have a keyframe yet. Generate a keyframe first.",
        )

    repo_root = REPO_ROOT.resolve()
    keyframe_file = (repo_root / raw_keyframe).resolve()
    if repo_root not in keyframe_file.parents or not keyframe_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Keyframe file for scene {scene_number} was not found on disk.",
        )

    clips_dir = (project_dir / "clips").resolve()
    if project_dir not in clips_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid clips path.")

    output_file = (clips_dir / f"scene_{scene_number}.mp4").resolve()
    if clips_dir not in output_file.parents:
        raise HTTPException(status_code=400, detail="Invalid clip output path.")

    planned_duration = float(scene.get("duration_seconds") or 5)
    probed_audio_duration: float | None = None
    raw_audio = scene.get("audio_path")
    if raw_audio:
        audio_candidate = (repo_root / str(raw_audio)).resolve()
        if repo_root in audio_candidate.parents and audio_candidate.is_file():
            probed_audio_duration = await asyncio.to_thread(
                probe_media_duration,
                audio_candidate,
            )

    effective_duration = planned_duration
    if probed_audio_duration is not None and probed_audio_duration + 0.15 > effective_duration:
        effective_duration = probed_audio_duration + 0.15
    effective_duration = max(1.0, min(60.0, effective_duration))

    clean_runway_key = (x_runway_key or "").strip()
    if clean_runway_key and keyframe_file.suffix.lower() in KEYFRAME_IMAGE_EXTENSIONS:
        runway_provider = RunwayVideoProvider(api_key=clean_runway_key)
        render_result = await asyncio.to_thread(
            runway_provider.generate_clip,
            keyframe_path=str(keyframe_file),
            prompt_text=scene.get("visual_prompt") or scene.get("title") or f"Scene {scene_number}",
            output_path=str(output_file),
            duration=int(math.ceil(effective_duration)),
        )
    else:
        render_result = await asyncio.to_thread(
            render_scene_clip,
            keyframe_path=str(keyframe_file),
            output_path=str(output_file),
            duration_seconds=effective_duration,
        )

    if probed_audio_duration is not None:
        render_result["effective_audio_duration"] = probed_audio_duration

    updated_scene = scene
    if render_result.get("rendered"):
        relative_clip_path = output_file.relative_to(REPO_ROOT).as_posix()
        saved_clip_duration = render_result.get("duration_seconds")
        if saved_clip_duration is None:
            saved_clip_duration = await asyncio.to_thread(probe_media_duration, output_file)
            if saved_clip_duration is not None:
                render_result["duration_seconds"] = saved_clip_duration
        saved = update_scene_clip(
            project_id=project_id,
            scene_number=scene_number,
            clip_path=relative_clip_path,
            clip_duration_seconds=saved_clip_duration,
        )
        if saved is not None:
            updated_scene = saved
        render_result["output_path"] = relative_clip_path

    return {
        "render": render_result,
        "scene": updated_scene,
    }


@app.get("/projects/{project_id}/clips/{filename}")
async def get_project_clip(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)

    clips_dir = (project_dir / "clips").resolve()
    if project_dir not in clips_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid clips path.")

    target_file = (clips_dir / safe_filename).resolve()
    if clips_dir not in target_file.parents or not target_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Clip '{safe_filename}' not found in project '{project_id}'.",
        )

    if target_file.suffix.lower() == ".mp4":
        media_type = "video/mp4"
    else:
        guessed, _ = mimetypes.guess_type(str(target_file))
        media_type = guessed or "application/octet-stream"

    return FileResponse(target_file, media_type=media_type)


@app.post("/projects/{project_id}/scenes/{scene_number}/keyframe/upload")
async def upload_scene_keyframe(
    project_id: str,
    scene_number: int,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")

    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    scene = get_scene(project_id=project_id, scene_number=scene_number)
    if scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )

    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")

    safe_upload_name = Path(file.filename).name
    ext = Path(safe_upload_name).suffix.lower()
    if ext not in KEYFRAME_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only .png, .jpg, and .jpeg keyframe images are allowed.",
        )

    try:
        image_bytes = await file.read()
    finally:
        await file.close()

    is_valid, reason = validate_image_bytes(image_bytes, ext)
    if not is_valid:
        raise HTTPException(status_code=400, detail=reason)

    keyframes_dir = (project_dir / "keyframes").resolve()
    if project_dir not in keyframes_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid keyframes path.")
    keyframes_dir.mkdir(parents=True, exist_ok=True)

    output_file = (keyframes_dir / f"scene_{scene_number}{ext}").resolve()
    if keyframes_dir not in output_file.parents:
        raise HTTPException(status_code=400, detail="Invalid keyframe output path.")

    with tempfile.NamedTemporaryFile(
        prefix=".kf_",
        suffix=ext,
        dir=str(keyframes_dir),
        delete=False,
    ) as tmp_file:
        tmp_path = Path(tmp_file.name)
        tmp_file.write(image_bytes)
    try:
        os.replace(tmp_path, output_file)
    except PermissionError as exc:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise HTTPException(
            status_code=409,
            detail=f"Cannot overwrite '{output_file.name}' because it is open in another app.",
        ) from exc

    _remove_superseded_files(
        keyframes_dir,
        f"scene_{scene_number}",
        output_file,
        (".png", ".jpg", ".jpeg", ".svg"),
    )

    relative_keyframe_path = output_file.relative_to(REPO_ROOT).as_posix()
    updated = update_scene_keyframe(
        project_id=project_id,
        scene_number=scene_number,
        keyframe_path=relative_keyframe_path,
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    return updated


@app.post("/projects/{project_id}/scenes/{scene_number}/audio")
async def generate_scene_audio(
    project_id: str,
    scene_number: int,
    x_elevenlabs_key: str | None = Header(default=None, alias="X-ElevenLabs-Key"),
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")

    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    scene = get_scene(project_id=project_id, scene_number=scene_number)
    if scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )

    characters = list_characters(project_id)
    voice_preset = next(
        (str(c["voice_preset"]) for c in characters if c.get("voice_preset")),
        None,
    )

    audio_dir = (project_dir / "audio").resolve()
    if project_dir not in audio_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid audio path.")
    audio_dir.mkdir(parents=True, exist_ok=True)

    clean_elevenlabs_key = (x_elevenlabs_key or "").strip()
    narration_text = scene.get("narration") or scene.get("title") or f"Scene {scene_number}"

    dialogue_lines = parse_dialogue_lines(narration_text)
    speaker_lines = [entry for entry in dialogue_lines if entry.get("speaker")]
    distinct_speakers = {str(entry["speaker"]).lower() for entry in speaker_lines}
    use_multi_speaker = len(speaker_lines) >= 2 or len(distinct_speakers) >= 2
    single_dialogue_line = (
        dialogue_lines[0]
        if (len(dialogue_lines) == 1 and dialogue_lines[0].get("speaker"))
        else None
    )
    single_track_text = (
        str(single_dialogue_line["line"]).strip()
        if single_dialogue_line is not None
        else narration_text
    )
    single_track_voice = (
        resolve_voice_for_speaker(single_dialogue_line["speaker"], characters)
        if single_dialogue_line is not None
        else voice_preset
    )

    audio_info: dict[str, Any] | None = None
    output_file: Path | None = None
    multi_concat_error: str | None = None

    if use_multi_speaker:
        multi_tmp_dir = Path(tempfile.mkdtemp(prefix=".tts_lines_", dir=str(audio_dir)))
        segment_paths: list[str] = []
        providers_used: list[str] = []
        speakers_used: list[str] = []
        fallback_reasons: list[str] = []
        try:
            for idx, entry in enumerate(dialogue_lines, start=1):
                speaker = entry.get("speaker")
                line_text = str(entry.get("line") or "").strip()
                if not line_text:
                    continue
                speaker_label = str(speaker).strip() if speaker else "narrator"
                if speaker_label not in speakers_used:
                    speakers_used.append(speaker_label)
                line_voice = resolve_voice_for_speaker(speaker, characters)

                if clean_elevenlabs_key:
                    seg_file = multi_tmp_dir / f"line_{idx:03d}.mp3"
                    try:
                        el_provider = ElevenLabsAudioProvider(api_key=clean_elevenlabs_key)
                        seg_info = await asyncio.to_thread(
                            el_provider.generate_narration,
                            text=line_text,
                            output_path=str(seg_file),
                            voice_preset=line_voice,
                        )
                        segment_paths.append(str(seg_file))
                        providers_used.append(str(seg_info.get("provider") or "elevenlabs"))
                    except ValueError as exc:
                        raise HTTPException(status_code=502, detail=str(exc)) from exc
                else:
                    seg_mp3 = multi_tmp_dir / f"line_{idx:03d}.mp3"
                    try:
                        edge_provider = EdgeTTSAudioProvider()
                        seg_info = await edge_provider.generate_narration_async(
                            text=line_text,
                            output_path=str(seg_mp3),
                            voice_preset=line_voice,
                        )
                        segment_paths.append(str(seg_mp3))
                        providers_used.append(str(seg_info.get("provider") or "edge_tts"))
                    except Exception as exc:
                        fallback_reasons.append(str(exc))
                        seg_wav = multi_tmp_dir / f"line_{idx:03d}.wav"
                        mock_provider = MockAudioProvider()
                        await asyncio.to_thread(
                            mock_provider.generate_narration,
                            text=line_text,
                            output_path=str(seg_wav),
                            voice_preset=line_voice,
                        )
                        segment_paths.append(str(seg_wav))
                        providers_used.append("mock")

            mp3_output = (audio_dir / f"scene_{scene_number}.mp3").resolve()
            if audio_dir not in mp3_output.parents:
                raise HTTPException(status_code=400, detail="Invalid audio output path.")

            if segment_paths:
                concat_ok = await asyncio.to_thread(
                    concat_audio_segments,
                    segment_paths,
                    str(mp3_output),
                )
                if concat_ok:
                    output_file = mp3_output
                    unique_providers = list(dict.fromkeys(providers_used))
                    primary_provider = (
                        unique_providers[0] if len(unique_providers) == 1 else "mixed"
                    )
                    probed_dur = await asyncio.to_thread(
                        probe_media_duration,
                        output_file,
                    )
                    audio_info = {
                        "status": "generated",
                        "provider": primary_provider,
                        "output_path": str(output_file),
                        "duration_seconds": probed_dur,
                        "size_bytes": output_file.stat().st_size,
                        "speakers_used": speakers_used,
                        "lines_count": len(segment_paths),
                        "message": (
                            f"Generated multi-speaker audio ({len(segment_paths)} lines across "
                            f"{len(speakers_used)} speaker(s)) via {primary_provider}."
                        ),
                    }
                    if fallback_reasons:
                        audio_info["fallback_reason"] = "; ".join(fallback_reasons[:2])
                else:
                    multi_concat_error = (
                        "Failed stitching multi-speaker audio segments with FFmpeg "
                        "(check that FFmpeg is installed and output file is not locked)."
                    )
                    logger.warning(
                        "Multi-speaker concat failed for %s scene %s; falling back to single-track.",
                        project_id,
                        scene_number,
                    )
        finally:
            shutil.rmtree(multi_tmp_dir, ignore_errors=True)

    # Single-block narration path (also handles single-line "Speaker: line" directly
    # using the matched character voice without calling FFmpeg concat).
    if audio_info is None or output_file is None:
        if clean_elevenlabs_key:
            output_file = (audio_dir / f"scene_{scene_number}.mp3").resolve()
            if audio_dir not in output_file.parents:
                raise HTTPException(status_code=400, detail="Invalid audio output path.")
            try:
                provider = ElevenLabsAudioProvider(api_key=clean_elevenlabs_key)
                audio_info = await asyncio.to_thread(
                    provider.generate_narration,
                    text=single_track_text,
                    output_path=str(output_file),
                    voice_preset=single_track_voice,
                )
            except ValueError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        else:
            mp3_file = (audio_dir / f"scene_{scene_number}.mp3").resolve()
            if audio_dir not in mp3_file.parents:
                raise HTTPException(status_code=400, detail="Invalid audio output path.")
            try:
                edge_provider = EdgeTTSAudioProvider()
                audio_info = await edge_provider.generate_narration_async(
                    text=single_track_text,
                    output_path=str(mp3_file),
                    voice_preset=single_track_voice,
                )
                output_file = mp3_file
            except Exception as exc:
                fallback_reason = str(exc)
                output_file = (audio_dir / f"scene_{scene_number}.wav").resolve()
                if audio_dir not in output_file.parents:
                    raise HTTPException(status_code=400, detail="Invalid audio output path.")
                mock_provider = MockAudioProvider()
                audio_info = await asyncio.to_thread(
                    mock_provider.generate_narration,
                    text=single_track_text,
                    output_path=str(output_file),
                    voice_preset=single_track_voice,
                )
                audio_info["fallback_reason"] = fallback_reason
                audio_info["message"] = (
                    f"edge-tts unavailable ({fallback_reason}); fell back to local mock WAV."
                )
        if multi_concat_error and audio_info is not None:
            existing_reason = audio_info.get("fallback_reason")
            audio_info["fallback_reason"] = (
                f"{multi_concat_error} | {existing_reason}"
                if existing_reason
                else multi_concat_error
            )
            audio_info["message"] = (
                f"{multi_concat_error} Fell back to single-track audio: {audio_info.get('message', '')}"
            ).strip()
        if single_dialogue_line is not None and audio_info is not None:
            audio_info["speakers_used"] = [str(single_dialogue_line["speaker"]).strip()]
            audio_info["lines_count"] = 1

    if audio_info.get("duration_seconds") is None:
        audio_info["duration_seconds"] = await asyncio.to_thread(
            probe_media_duration,
            output_file,
        )

    _remove_superseded_files(
        audio_dir,
        f"scene_{scene_number}",
        output_file,
        (".mp3", ".wav"),
    )

    relative_audio_path = output_file.relative_to(REPO_ROOT).as_posix()
    updated_scene = update_scene_audio(
        project_id=project_id,
        scene_number=scene_number,
        audio_path=relative_audio_path,
        audio_duration_seconds=audio_info.get("duration_seconds"),
    )
    if updated_scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    audio_info["output_path"] = relative_audio_path

    return {
        "audio": audio_info,
        "scene": updated_scene,
    }


@app.get("/projects/{project_id}/audio/{filename}")
async def get_project_audio(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)

    audio_dir = (project_dir / "audio").resolve()
    if project_dir not in audio_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid audio path.")

    target_file = (audio_dir / safe_filename).resolve()
    if audio_dir not in target_file.parents or not target_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Audio file '{safe_filename}' not found in project '{project_id}'.",
        )

    suffix = target_file.suffix.lower()
    if suffix == ".wav":
        media_type = "audio/wav"
    elif suffix == ".mp3":
        media_type = "audio/mpeg"
    else:
        guessed, _ = mimetypes.guess_type(str(target_file))
        media_type = guessed or "application/octet-stream"

    return FileResponse(target_file, media_type=media_type)


@app.post("/projects/{project_id}/panels/analyze")
async def analyze_project_panel(
    project_id: str,
    file: UploadFile = File(...),
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        project = get_project(project_id)
        if project is None:
            raise HTTPException(
                status_code=404,
                detail=f"Project '{project_id}' not found.",
            )

        clean_gemini_key = (x_gemini_key or "").strip()
        if not clean_gemini_key:
            raise HTTPException(
                status_code=400,
                detail="X-Gemini-Key header is required to analyze manhwa/comic panels.",
            )

        if not file.filename:
            raise HTTPException(
                status_code=400,
                detail="Uploaded panel must have a filename.",
            )

        safe_upload_name = Path(file.filename).name
        ext = Path(safe_upload_name).suffix.lower()
        if ext not in KEYFRAME_IMAGE_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail="Only .png, .jpg, and .jpeg panel images are allowed.",
            )

        image_bytes = await file.read()
        is_valid, reason = validate_image_bytes(image_bytes, ext)
        if not is_valid:
            raise HTTPException(status_code=400, detail=reason)

        mime_type = "image/png" if ext == ".png" else "image/jpeg"
        existing_scenes = list_scenes(project_id)
        next_scene_number = max(
            (int(s.get("scene_number") or 0) for s in existing_scenes),
            default=0,
        ) + 1

        characters = list_characters(project_id)
        known_characters = [
            summary
            for c in characters
            if (summary := _format_character_summary(c))
        ]

        try:
            analysis = await asyncio.to_thread(
                analyze_manhwa_panel,
                image_bytes=image_bytes,
                mime_type=mime_type,
                gemini_key=clean_gemini_key,
                scene_number=next_scene_number,
                known_characters=known_characters,
            )
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        keyframes_dir = (project_dir / "keyframes").resolve()
        if project_dir not in keyframes_dir.parents:
            raise HTTPException(status_code=400, detail="Invalid keyframes path.")
        keyframes_dir.mkdir(parents=True, exist_ok=True)

        output_file = (keyframes_dir / f"scene_{next_scene_number}{ext}").resolve()
        if keyframes_dir not in output_file.parents:
            raise HTTPException(status_code=400, detail="Invalid panel output path.")

        output_file.write_bytes(image_bytes)
        relative_keyframe_path = output_file.relative_to(REPO_ROOT).as_posix()

        dialogue_lines = [
            f"{entry['speaker']}: {entry['line']}"
            for entry in analysis.get("dialogue", [])
            if entry.get("line")
        ]
        base_narration = str(analysis.get("narration") or "").strip()
        if dialogue_lines:
            combined_narration = "\n".join(dialogue_lines)
        else:
            combined_narration = base_narration or str(analysis.get("title") or f"Panel {next_scene_number}")

        saved_scene = append_scene(
            project_id,
            {
                "scene_number": next_scene_number,
                "title": analysis["title"],
                "narration": combined_narration,
                "visual_prompt": analysis["visual_prompt"],
                "camera_angle": analysis["camera_angle"],
                "duration_seconds": analysis["duration_seconds"],
                "keyframe_path": relative_keyframe_path,
            },
        )

        return {
            "analysis": analysis,
            "scene": saved_scene,
            "provider_used": "gemini_vision",
        }
    finally:
        await file.close()


@app.post("/projects/{project_id}/export")
async def export_project_video(project_id: str) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    repo_root = REPO_ROOT.resolve()
    raw_scenes = list_scenes(project_id)
    resolved_scenes: list[dict[str, Any]] = []
    for scene in raw_scenes:
        entry = dict(scene)
        raw_clip = entry.get("clip_path")
        if raw_clip:
            clip_candidate = (repo_root / str(raw_clip)).resolve()
            entry["clip_path"] = (
                str(clip_candidate) if repo_root in clip_candidate.parents else None
            )
        raw_audio = entry.get("audio_path")
        if raw_audio:
            audio_candidate = (repo_root / str(raw_audio)).resolve()
            entry["audio_path"] = (
                str(audio_candidate) if repo_root in audio_candidate.parents else None
            )
        resolved_scenes.append(entry)

    exports_dir = (project_dir / "exports").resolve()
    if project_dir not in exports_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid exports path.")

    output_file = (exports_dir / "final.mp4").resolve()
    if exports_dir not in output_file.parents:
        raise HTTPException(status_code=400, detail="Invalid export output path.")

    export_result = await asyncio.to_thread(
        assemble_final_video,
        scenes=resolved_scenes,
        output_path=str(output_file),
    )

    updated_project = project
    if export_result.get("assembled"):
        relative_export_path = output_file.relative_to(REPO_ROOT).as_posix()
        saved = update_project_final_video(
            project_id=project_id,
            final_video_path=relative_export_path,
        )
        if saved is not None:
            updated_project = saved
        export_result["output_path"] = relative_export_path

    return {
        "export": export_result,
        "project": updated_project,
    }


@app.get("/projects/{project_id}/exports/{filename}")
async def get_project_export(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)

    exports_dir = (project_dir / "exports").resolve()
    if project_dir not in exports_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid exports path.")

    target_file = (exports_dir / safe_filename).resolve()
    if exports_dir not in target_file.parents or not target_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Export '{safe_filename}' not found in project '{project_id}'.",
        )

    if target_file.suffix.lower() == ".mp4":
        media_type = "video/mp4"
    else:
        guessed, _ = mimetypes.guess_type(str(target_file))
        media_type = guessed or "application/octet-stream"

    return FileResponse(target_file, media_type=media_type)
