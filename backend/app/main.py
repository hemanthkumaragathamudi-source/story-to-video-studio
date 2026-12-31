import asyncio
import csv
import io
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from app.models.database import (
    DuplicateJobError,
    VALID_CONSISTENCY_MODES,
    VALID_REFERENCE_CATEGORIES,
    add_character,
    add_character_outfit,
    add_character_reference,
    add_image_asset,
    add_shot,
    append_scene,
    apply_scene_reorder,
    count_project_split_impact,
    delete_character,
    delete_character_outfit,
    delete_character_reference,
    delete_image_asset,
    delete_scene,
    delete_scene_character_assignment,
    delete_shot,
    get_character,
    get_character_outfit,
    get_character_reference as db_get_character_reference,
    get_document_page,
    get_image_asset,
    get_job,
    get_latest_story_analysis,
    get_project,
    get_provider_usage_summary,
    get_scene,
    get_scene_by_id,
    get_scene_character_assignment,
    get_shot,
    init_db,
    list_character_outfits,
    list_character_references,
    list_characters,
    list_document_pages,
    list_image_assets,
    list_jobs,
    list_project_shots,
    list_projects,
    list_scene_character_assignments,
    list_scenes,
    list_shots,
    log_provider_usage,
    merge_adjacent_scenes,
    add_audio_license,
    add_sfx_event,
    add_subtitle_cue,
    delete_audio_license,
    delete_sfx_event,
    delete_subtitle_cue,
    get_monthly_usage_summary,
    get_sfx_event,
    list_audio_licenses,
    list_sfx_events,
    list_subtitles,
    reorder_character_references,
    reorder_shots,
    replace_document_pages,
    replace_scenes,
    replace_subtitles,
    save_export_validation,
    save_story_analysis,
    set_scene_review_status,
    set_shot_review_status,
    split_scene_row,
    update_audio_license,
    update_character,
    update_character_outfit,
    update_character_reference,
    update_document_page,
    update_project_export_settings,
    update_project_final_video,
    update_project_music,
    update_project_music_settings,
    update_project_settings,
    update_scene,
    update_scene_audio,
    update_scene_character_assignment,
    update_scene_clip,
    update_scene_keyframe,
    update_sfx_event,
    update_shot,
    update_shot_clip,
    update_shot_keyframe,
    update_shot_sfx,
    update_subtitle_cue,
    upsert_project,
    upsert_scene_character_assignment,
)
from app.providers.audio_provider import (
    DEFAULT_TTS_VOICES,
    EdgeTTSAudioProvider,
    ElevenLabsAudioProvider,
    MockAudioProvider,
    concat_audio_segments,
    list_all_edge_voices,
    list_audio_providers,
    normalize_voice_pitch,
    normalize_voice_rate,
    parse_dialogue_lines,
    resolve_voice_profile_for_speaker,
    synthesize_voice_preview,
)
from app.providers.base import (
    VIDEO_PROVIDER_CAPABILITIES,
    FFmpegLocalVideoProvider,
    VideoGenerationRequest,
    list_registered_video_providers,
    validate_video_generation_request,
)
from app.logging_setup import configure_backend_logging
from app.providers.runway_provider import (
    RUNWAY_EST_USD_PER_SEC,
    RUNWAY_MODEL_EST_USD_PER_SEC,
    RUNWAY_SAFE_DEFAULT_MODEL,
    RUNWAY_SUPPORTED_MODELS,
    RunwayVideoProvider,
)
from app.providers.veo_provider import (
    VEO_EST_USD_PER_SEC,
    VEO_FORCED_REF_DURATION,
    VEO_SUPPORTED_DURATIONS,
    resolve_veo_model,
)
from app.providers.image_provider import MockImageProvider, get_image_provider
from app.providers.ocr_provider import (
    GeminiVisionOCRProvider,
    ManualFallbackProvider,
    RapidOCRProvider,
    check_local_ocr_available,
)
from app.providers.registry import list_all_providers, ping_provider, redact_secrets
from app.services.character_prompt_builder import (
    build_scene_reference_bundle,
    suggest_characters_in_scene_text,
)
from app.services.document_parser import (
    extract_document_text,
    validate_docx_bytes,
    validate_pdf_bytes,
)
from app.services.job_manager import SUPPORTED_JOB_TYPES, job_manager
from app.services.pdf_processor import check_pdf_capabilities, process_pdf_file
from app.services.scene_splitter import split_story_with_ai
from app.services.story_analyzer import analyze_story
from app.services.subtitle_service import (
    export_ass,
    export_srt,
    generate_subtitles_for_project,
    normalize_subtitle_style,
)
from app.services.vision_analyzer import analyze_manhwa_panel
from app.services.video_assembler import (
    ASPECT_RATIO_DIMENSIONS,
    SUPPORTED_AUDIO_BITRATES,
    SUPPORTED_CAMERA_MOVEMENTS,
    SUPPORTED_EXPORT_FPS,
    SUPPORTED_EXPORT_RESOLUTIONS,
    SUPPORTED_TRANSITIONS,
    SUPPORTED_VFX_KEYS,
    assemble_final_video,
    check_ffmpeg_available,
    parse_resolution,
    probe_image_dimensions,
    probe_media_duration,
    render_scene_clip,
    render_shots_to_scene_clip,
    validate_exported_video,
    validate_vfx_effects,
)

load_dotenv()

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = REPO_ROOT / "storage" / "projects"
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
STORY_EXTENSIONS = {".txt", ".md", ".docx"}
KEYFRAME_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
AUDIO_UPLOAD_EXTENSIONS = {".mp3", ".wav"}
ALLOWED_UPLOAD_EXTENSIONS = {".txt", ".md", ".docx", ".png", ".jpg", ".jpeg", ".pdf"}
PREVIEW_EXTENSIONS = {".mp4", ".mp3", ".wav", ".png", ".jpg", ".jpeg", ".svg"}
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
    configure_backend_logging()
    init_db()
    job_manager.set_executor(_execute_background_job)
    job_manager.start()
    try:
        yield
    finally:
        job_manager.stop()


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
    confirm_replace: bool | None = None


class VoicePreviewRequest(BaseModel):
    voice_preset: str = Field(..., min_length=1)
    text: str | None = None
    rate: str = "+0%"
    pitch: str = "+0Hz"
    provider: str = "edge_tts"


class CharacterCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    description: str = ""
    reference_image_path: str | None = None
    voice_preset: str | None = None
    voice_rate: str = "+0%"
    voice_pitch: str = "+0Hz"
    voice_language: str = "en-US"
    voice_provider: str = "edge_tts"
    body_type: str | None = None
    height: str | None = None
    hair: str | None = None
    outfit: str | None = None
    art_style: str | None = None
    accessories: str | None = None
    personality: str | None = None
    facial_features: str | None = None
    eye_color: str | None = None
    character_role: str | None = None
    consistency_mode: str = "locked"
    consistency_instructions: str | None = None


class CharacterUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    reference_image_path: str | None = None
    voice_preset: str | None = None
    voice_rate: str | None = None
    voice_pitch: str | None = None
    voice_language: str | None = None
    voice_provider: str | None = None
    body_type: str | None = None
    height: str | None = None
    hair: str | None = None
    outfit: str | None = None
    art_style: str | None = None
    accessories: str | None = None
    personality: str | None = None
    facial_features: str | None = None
    eye_color: str | None = None
    character_role: str | None = None
    consistency_mode: str | None = None
    consistency_instructions: str | None = None


class CharacterReferenceUpdateRequest(BaseModel):
    label: str | None = None
    category: str | None = None
    description: str | None = None
    is_primary: bool | None = None
    outfit_id: int | None = None


class CharacterReferenceReorderRequest(BaseModel):
    ref_ids: list[int] = Field(..., min_length=1)


class CharacterOutfitCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    description: str | None = None
    is_default: bool = False


class CharacterOutfitUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    is_default: bool | None = None


class SceneCharacterAssignRequest(BaseModel):
    character_id: int
    outfit_id: int | None = None
    consistency_override: str | None = None
    appearance_override: str | None = None


class SceneCharacterUpdateRequest(BaseModel):
    outfit_id: int | None = None
    consistency_override: str | None = None
    appearance_override: str | None = None
    sort_order: int | None = None


class VideoPrepareRequest(BaseModel):
    provider_id: str = "ffmpeg"
    generation_mode: str = "image_to_video"
    duration_seconds: float | None = None
    negative_prompt: str = ""
    use_character_memory: bool = True
    model: str | None = None
    prompt_override: str | None = None


def _resolve_runway_model(model: str | None) -> str:
    """Resolve optional Runway model, defaulting to cost-safe gen4_turbo."""
    cleaned = (model or "").strip().lower() if isinstance(model, str) else ""
    if not cleaned:
        return RUNWAY_SAFE_DEFAULT_MODEL
    if cleaned not in RUNWAY_SUPPORTED_MODELS:
        raise ValueError(
            f"Unsupported Runway model '{cleaned}'. Allowed: {', '.join(RUNWAY_SUPPORTED_MODELS)}."
        )
    return cleaned


def _clean_optional_text(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


MAX_REFERENCE_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB hard cap
REFERENCE_UPLOAD_CHUNK_BYTES = 64 * 1024
REFERENCE_THUMB_MAX_WIDTH = 256


async def _read_upload_with_limit(
    file: UploadFile,
    max_bytes: int = MAX_REFERENCE_IMAGE_BYTES,
) -> bytes:
    """Read an UploadFile in 64 KB chunks and abort with HTTP 413 if max_bytes is exceeded."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(REFERENCE_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded file exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _thumb_path_for(chars_dir: Path, filename: str) -> Path:
    thumbs_dir = (chars_dir / ".thumbs").resolve()
    stem = Path(filename).stem
    return (thumbs_dir / f"{stem}_w{REFERENCE_THUMB_MAX_WIDTH}.png").resolve()


def _remove_reference_thumb(chars_dir: Path, filename: str) -> None:
    thumbs_dir = (chars_dir / ".thumbs").resolve()
    if chars_dir not in thumbs_dir.parents or not thumbs_dir.is_dir():
        return
    stem = Path(filename).stem
    for cand in thumbs_dir.glob(f"{stem}_w*.png"):
        resolved = cand.resolve()
        if thumbs_dir in resolved.parents and resolved.is_file():
            try:
                resolved.unlink()
            except OSError as exc:
                logger.warning("Failed removing thumbnail %s: %s", resolved.name, exc)


def _generate_reference_thumb(src_file: Path, thumb_file: Path, max_width: int = REFERENCE_THUMB_MAX_WIDTH) -> bool:
    """Generate a cached PNG thumbnail via FFmpeg without modifying the original image."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None or not src_file.is_file():
        return False
    thumb_file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=".thumb_",
        suffix=".png",
        dir=str(thumb_file.parent),
        delete=False,
    ) as tmp:
        tmp_path = Path(tmp.name)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(src_file),
        "-vf",
        f"scale='min({int(max_width)},iw)':-2",
        "-frames:v",
        "1",
        str(tmp_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
        if res.returncode == 0 and tmp_path.is_file() and tmp_path.stat().st_size > 0:
            os.replace(tmp_path, thumb_file)
            return True
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Thumbnail generation failed for %s: %s", src_file.name, exc)
    try:
        if tmp_path.exists():
            tmp_path.unlink()
    except OSError:
        pass
    return False


def _compile_scene_render_context(
    project_id: str,
    scene: dict[str, Any],
    provider_id: str,
    keyframe_path: str,
    duration_seconds: float,
    aspect_ratio: str,
) -> tuple[dict[str, Any], str, VideoGenerationRequest, dict[str, Any]]:
    """Compile Stage 3 character reference bundle and validate against provider capabilities."""
    sid = scene.get("id")
    assignments = (
        list_scene_character_assignments(project_id, int(sid))
        if sid is not None
        else []
    )
    chars_by_id, outfits_by_id, refs_by_char, default_outfits = _collect_scene_memory_maps(project_id)
    bundle = build_scene_reference_bundle(
        scene,
        assignments,
        chars_by_id,
        outfits_by_id,
        refs_by_char,
        default_outfits_by_char_id=default_outfits,
    )
    fallback_prompt = str(scene.get("visual_prompt") or scene.get("title") or f"Scene {scene.get('scene_number')}")
    compiled_prompt = (bundle.get("prompt_text") or "").strip() or fallback_prompt
    ref_paths = [str(r["image_path"]) for r in bundle["reference_images"] if r.get("image_path")]
    char_context = "\n".join(c["prompt_block"] for c in bundle["characters"] if c.get("prompt_block"))
    mode = "character_guided" if assignments else "image_to_video"
    req = VideoGenerationRequest(
        keyframe_path=keyframe_path,
        prompt_text=compiled_prompt,
        output_path=f"storage/projects/{project_id}/clips/scene_{scene.get('scene_number')}.mp4",
        duration_seconds=duration_seconds,
        aspect_ratio=aspect_ratio,
        generation_mode=mode,
        reference_image_paths=ref_paths,
        character_context=char_context,
    )
    caps = dict(VIDEO_PROVIDER_CAPABILITIES.get(provider_id, {}))
    validation = validate_video_generation_request(
        caps,
        req,
        provider_id=provider_id,
        character_count=len(bundle["characters"]),
    )
    return bundle, compiled_prompt, req, validation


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
        ("accessories", "accessories"),
        ("personality", "personality"),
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


@app.get("/system/audio-providers")
async def get_system_audio_providers() -> dict[str, Any]:
    return {"audio_providers": list_audio_providers()}


@app.post("/audio/preview")
async def preview_tts_voice(payload: VoicePreviewRequest) -> Response:
    voice_preset = payload.voice_preset.strip()
    if not voice_preset:
        raise HTTPException(status_code=400, detail="voice_preset must not be empty.")
    prov = (payload.provider or "edge_tts").strip().lower()
    try:
        audio_bytes = await synthesize_voice_preview(
            voice_preset=voice_preset,
            sample_text=payload.text,
            rate=payload.rate,
            pitch=payload.pitch,
            provider_id=prov,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    media_type = "audio/mpeg" if prov == "edge_tts" else "audio/wav"
    return Response(content=audio_bytes, media_type=media_type)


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
    elif ext == ".pdf":
        ok, reason = validate_pdf_bytes(data)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
    elif ext == ".docx":
        ok, reason = validate_docx_bytes(data)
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


@app.get("/projects/{project_id}/split/impact")
async def get_project_split_impact(project_id: str) -> dict[str, Any]:
    """Read-only report of existing scenes, shots, assignments, and media wiped on re-split."""
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    impact = count_project_split_impact(project_id)
    has_impact = any(
        impact[k] > 0
        for k in ("scene_count", "shot_count", "assignment_count", "rendered_clip_count", "audio_count", "keyframe_count")
    )
    return {
        "project_id": project_id,
        **impact,
        "has_destructive_impact": has_impact,
    }


@app.post("/projects/{project_id}/split")
async def split_project_story(
    project_id: str,
    payload: SplitStoryRequest | None = Body(default=None),
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
    x_groq_key: str | None = Header(default=None, alias="X-Groq-Key"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> Any:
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
        story_text = await asyncio.to_thread(extract_document_text, target_file)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if payload is not None and payload.confirm_replace is False:
        impact = count_project_split_impact(project_id)
        if any(
            impact[k] > 0
            for k in ("scene_count", "shot_count", "assignment_count", "rendered_clip_count", "audio_count", "keyframe_count")
        ):
            return JSONResponse(
                status_code=409,
                content={
                    "code": "confirm_replace_required",
                    "detail": (
                        f"Re-splitting replaces {impact['scene_count']} scene(s), "
                        f"cascades {impact['shot_count']} shot(s) and {impact['assignment_count']} character assignment(s), "
                        f"and unlinks {impact['rendered_clip_count']} rendered clip(s)."
                    ),
                    "impact": impact,
                },
            )

    offline = bool(project.get("offline_mode")) or (isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true")
    eff_gemini = x_gemini_key if (not offline and isinstance(x_gemini_key, str)) else None
    eff_groq = x_groq_key if (not offline and isinstance(x_groq_key, str)) else None

    try:
        generated_scenes, provider_used = await asyncio.to_thread(
            split_story_with_ai,
            story_text,
            style=project.get("style") or "anime",
            gemini_key=eff_gemini,
            groq_key=eff_groq,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=redact_secrets(str(exc), [x_gemini_key, x_groq_key]),
        ) from exc
    if provider_used in {"gemini", "groq"}:
        log_provider_usage(
            project_id=project_id,
            provider=provider_used,
            domain="llm",
            model=provider_used,
            duration_seconds=0.0,
            estimated_cost_usd=0.0,
            status="succeeded",
        )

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
    consistency_mode = (payload.consistency_mode or "locked").strip().lower()
    if consistency_mode not in VALID_CONSISTENCY_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid consistency_mode '{consistency_mode}'. Allowed: {', '.join(VALID_CONSISTENCY_MODES)}.",
        )
    return add_character(
        project_id=project_id,
        name=name,
        description=description,
        reference_image_path=reference_image_path,
        voice_preset=voice_preset,
        voice_rate=normalize_voice_rate(payload.voice_rate),
        voice_pitch=normalize_voice_pitch(payload.voice_pitch),
        voice_language=(payload.voice_language or "en-US").strip() or "en-US",
        voice_provider=(payload.voice_provider or "edge_tts").strip().lower() or "edge_tts",
        body_type=_clean_optional_text(payload.body_type),
        height=_clean_optional_text(payload.height),
        hair=_clean_optional_text(payload.hair),
        outfit=_clean_optional_text(payload.outfit),
        art_style=_clean_optional_text(payload.art_style),
        accessories=_clean_optional_text(payload.accessories),
        personality=_clean_optional_text(payload.personality),
        facial_features=_clean_optional_text(payload.facial_features),
        eye_color=_clean_optional_text(payload.eye_color),
        character_role=_clean_optional_text(payload.character_role),
        consistency_mode=consistency_mode,
        consistency_instructions=_clean_optional_text(payload.consistency_instructions),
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
        elif key == "voice_rate":
            cleaned_updates["voice_rate"] = normalize_voice_rate(value)
        elif key == "voice_pitch":
            cleaned_updates["voice_pitch"] = normalize_voice_pitch(value)
        elif key == "voice_language":
            cleaned_updates["voice_language"] = (str(value).strip() if value else "") or "en-US"
        elif key == "voice_provider":
            cleaned_updates["voice_provider"] = (str(value).strip().lower() if value else "") or "edge_tts"
        elif key == "consistency_mode":
            mode = (str(value).strip().lower() if value else "locked")
            if mode not in VALID_CONSISTENCY_MODES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid consistency_mode '{mode}'. Allowed: {', '.join(VALID_CONSISTENCY_MODES)}.",
                )
            cleaned_updates["consistency_mode"] = mode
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

        data = await _read_upload_with_limit(file, MAX_REFERENCE_IMAGE_BYTES)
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
        _remove_reference_thumb(chars_dir, f"char_{character_id}.png")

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


@app.get("/projects/{project_id}/characters/references/{filename}/thumb")
async def get_character_reference_thumbnail(project_id: str, filename: str) -> FileResponse:
    """Serve a cached 256px-wide thumbnail for a character reference image (original untouched)."""
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)

    chars_dir = (project_dir / "characters").resolve()
    if project_dir not in chars_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid characters path.")

    src_file = (chars_dir / safe_filename).resolve()
    if chars_dir not in src_file.parents or not src_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Reference image '{safe_filename}' not found in project '{project_id}'.",
        )

    thumb_file = _thumb_path_for(chars_dir, safe_filename)
    thumbs_dir = (chars_dir / ".thumbs").resolve()
    if thumbs_dir in thumb_file.parents:
        if thumb_file.is_file() and thumb_file.stat().st_mtime >= src_file.stat().st_mtime:
            return FileResponse(thumb_file, media_type="image/png")
        generated = await asyncio.to_thread(_generate_reference_thumb, src_file, thumb_file)
        if generated and thumb_file.is_file():
            return FileResponse(thumb_file, media_type="image/png")

    guessed, _ = mimetypes.guess_type(str(src_file))
    return FileResponse(src_file, media_type=guessed or "application/octet-stream")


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
    project_dir = _resolve_project_dir(project_id)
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
    chars_dir = (project_dir / "characters").resolve()
    removed_files = 0
    if project_dir in chars_dir.parents and chars_dir.is_dir():
        for pattern in (f"char_{character_id}.*", f"char_{character_id}_*.*"):
            for cand in chars_dir.glob(pattern):
                resolved = cand.resolve()
                if chars_dir in resolved.parents and resolved.is_file():
                    try:
                        resolved.unlink()
                        _remove_reference_thumb(chars_dir, resolved.name)
                        removed_files += 1
                    except OSError as exc:
                        logger.warning("Failed deleting character file %s: %s", resolved.name, exc)
    return {
        "deleted": True,
        "project_id": project_id,
        "character_id": character_id,
        "removed_files": removed_files,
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

    character_descriptions = _scene_character_summaries(project_id, scene)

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
    _archive_image_asset(
        project_id=project_id,
        src_file=actual_file,
        source_type="mock_placeholder",
        original_filename=actual_file.name,
        label=f"Mock Scene {scene_number}",
    )
    updated = update_scene_keyframe(
        project_id=project_id,
        scene_number=scene_number,
        keyframe_path=relative_keyframe_path,
        keyframe_source="mock_placeholder",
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
    x_confirm_paid: str | None = Header(default=None, alias="X-Confirm-Paid"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
    x_runway_model: str | None = Header(default=None, alias="X-Runway-Model"),
) -> Any:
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

    repo_root = REPO_ROOT.resolve()
    raw_keyframe = scene.get("keyframe_path")
    clips_dir = (project_dir / "clips").resolve()
    if project_dir not in clips_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid clips path.")

    output_file = (clips_dir / f"scene_{scene_number}.mp4").resolve()
    if clips_dir not in output_file.parents:
        raise HTTPException(status_code=400, detail="Invalid clip output path.")

    production_mode = str(project.get("production_mode") or "free_local").lower()
    aspect_ratio = str(project.get("aspect_ratio") or "16:9")

    scene_shots = list_shots(int(scene["id"])) if scene.get("id") is not None else []
    if scene_shots:
        resolved_shots: list[dict[str, Any]] = []
        for s in scene_shots:
            s_copy = dict(s)
            for field in ("keyframe_path", "sfx_path"):
                raw_p = s_copy.get(field)
                if raw_p:
                    cand = (repo_root / str(raw_p)).resolve()
                    s_copy[field] = str(cand) if repo_root in cand.parents else None
            resolved_shots.append(s_copy)
        render_result = await asyncio.to_thread(
            render_shots_to_scene_clip,
            shots=resolved_shots,
            output_path=str(output_file),
            aspect_ratio=aspect_ratio,
        )
        probed_audio_duration = None
    else:
        if not raw_keyframe:
            raise HTTPException(
                status_code=400,
                detail=f"Scene {scene_number} does not have a keyframe yet. Generate a keyframe first.",
            )

        keyframe_file = (repo_root / raw_keyframe).resolve()
        if repo_root not in keyframe_file.parents or not keyframe_file.is_file():
            raise HTTPException(
                status_code=404,
                detail=f"Keyframe file for scene {scene_number} was not found on disk.",
            )

        planned_duration = float(scene.get("duration_seconds") or 5)
        probed_audio_duration = None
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
        offline = bool(project.get("offline_mode")) or (isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true")
        wants_paid = (
            not offline
            and production_mode == "premium"
            and bool(clean_runway_key)
            and keyframe_file.suffix.lower() in KEYFRAME_IMAGE_EXTENSIONS
        )
        if wants_paid:
            try:
                selected_runway_model = _resolve_runway_model(x_runway_model)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            runway_provider = RunwayVideoProvider(
                api_key=clean_runway_key,
                model=selected_runway_model,
            )
            estimate = runway_provider.estimate_cost(effective_duration, aspect_ratio)
            confirmed = (x_confirm_paid or "").strip().lower() == "true"
            budget_limit = project.get("budget_limit_usd")
            # Strictly enforce project budget cap even when X-Confirm-Paid: true
            # (matches _worker_render_scene behavior).
            if budget_limit is not None:
                spent = float(get_provider_usage_summary(project_id).get("total_estimated_usd") or 0.0)
                if spent + float(estimate["estimated_usd"]) > float(budget_limit):
                    return JSONResponse(
                        status_code=402,
                        content={
                            "code": "budget_exceeded",
                            "detail": (
                                f"Project budget limit (${float(budget_limit):.2f} USD) would be exceeded "
                                f"(spent ${spent:.2f} + est. ${estimate['estimated_usd']:.2f}). "
                                "Raise the project budget limit to proceed."
                            ),
                            "estimate": estimate,
                            "spent_usd": round(spent, 4),
                            "budget_limit_usd": float(budget_limit),
                        },
                    )
            if not confirmed:
                return JSONResponse(
                    status_code=402,
                    content={
                        "code": "approval_required",
                        "detail": (
                            f"Premium render via Runway requires explicit approval "
                            f"(estimated ${estimate['estimated_usd']:.2f} USD). "
                            "Send X-Confirm-Paid: true to proceed."
                        ),
                        "estimate": estimate,
                    },
                )
            bundle, compiled_prompt, _req, validation = _compile_scene_render_context(
                project_id=project_id,
                scene=scene,
                provider_id="runway",
                keyframe_path=str(keyframe_file),
                duration_seconds=effective_duration,
                aspect_ratio=aspect_ratio,
            )
            staging_dir = _resolve_staging_dir(project_dir)
            staging_dir.mkdir(parents=True, exist_ok=True)
            stage_tag = uuid.uuid4().hex[:8]
            staged_file = (staging_dir / f"scene_{scene_number}_{stage_tag}.mp4").resolve()
            if staging_dir not in staged_file.parents:
                raise HTTPException(status_code=400, detail="Invalid staging output path.")
            render_result = await asyncio.to_thread(
                runway_provider.generate_clip,
                keyframe_path=str(keyframe_file),
                prompt_text=compiled_prompt[:2048],
                output_path=str(staged_file),
                duration=int(math.ceil(effective_duration)),
                aspect_ratio=aspect_ratio,
            )
            log_provider_usage(
                project_id=project_id,
                provider="runway",
                domain="video",
                model=runway_provider.model,
                scene_number=scene_number,
                duration_seconds=float(estimate["duration_seconds"]),
                estimated_cost_usd=float(estimate["estimated_usd"]),
                status=str(render_result.get("status") or "attempted"),
            )
            render_result["estimated_cost_usd"] = estimate["estimated_usd"]
            render_result["model"] = runway_provider.model
            render_result["character_memory_used"] = bool(bundle["characters"])
            render_result["character_count"] = len(bundle["characters"])
            render_result["reference_bundle_warnings"] = bundle["warnings"]
            render_result["validation"] = validation
            render_result["provider_note"] = (
                "Compiled character memory prompt guidance sent; Runway image_to_video consumes 1 keyframe image only."
                if bundle["characters"]
                else "Single-keyframe Runway image_to_video render."
            )
            if render_result.get("rendered"):
                staged_rel = staged_file.relative_to(REPO_ROOT).as_posix()
                staged_dur = render_result.get("duration_seconds")
                if staged_dur is None:
                    staged_dur = await asyncio.to_thread(probe_media_duration, staged_file)
                    if staged_dur is not None:
                        render_result["duration_seconds"] = staged_dur
                _write_staged_clip_meta(
                    staging_dir=staging_dir,
                    scene_number=scene_number,
                    filename=staged_file.name,
                    provider="runway",
                    model=runway_provider.model,
                    estimated_cost_usd=float(estimate["estimated_usd"]),
                    duration_seconds=staged_dur,
                    task_id=render_result.get("task_id"),
                )
                render_result["staged"] = True
                render_result["staged_filename"] = staged_file.name
                render_result["output_path"] = staged_rel
                render_result["status"] = "staged_pending_approval"
                render_result["message"] = (
                    "Paid Runway clip staged for preview. Accept to replace the active scene clip or Reject to discard."
                )
        else:
            bundle, _compiled_prompt, _req, validation = _compile_scene_render_context(
                project_id=project_id,
                scene=scene,
                provider_id="ffmpeg",
                keyframe_path=str(keyframe_file),
                duration_seconds=effective_duration,
                aspect_ratio=aspect_ratio,
            )
            render_result = await asyncio.to_thread(
                render_scene_clip,
                keyframe_path=str(keyframe_file),
                output_path=str(output_file),
                duration_seconds=effective_duration,
                effects=scene.get("effects") if isinstance(scene.get("effects"), dict) else None,
                aspect_ratio=aspect_ratio,
            )
            render_result["provider"] = "ffmpeg"
            render_result["estimated_cost_usd"] = 0.0
            render_result["character_memory_used"] = False
            render_result["character_count"] = len(bundle["characters"])
            render_result["character_memory_warnings"] = (
                list(bundle["warnings"]) + list(validation["warnings"])
            )
            render_result["validation"] = validation
            render_result["animation_note"] = (
                "Local FFmpeg Ken Burns animates a static keyframe image only (not AI character video generation)."
            )
            if production_mode != "premium" and clean_runway_key:
                render_result["mode_note"] = (
                    f"Blocked paid Runway API because project is in '{production_mode}' mode."
                )

    if probed_audio_duration is not None:
        render_result["effective_audio_duration"] = probed_audio_duration

    updated_scene = scene
    if render_result.get("rendered") and not render_result.get("staged"):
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
    _archive_image_asset(
        project_id=project_id,
        src_file=output_file,
        source_type="imported",
        original_filename=safe_upload_name,
        label=f"Imported Scene {scene_number}",
    )
    updated = update_scene_keyframe(
        project_id=project_id,
        scene_number=scene_number,
        keyframe_path=relative_keyframe_path,
        keyframe_source="imported",
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    return updated


def _synthesize_line_with_profile(
    *,
    text: str,
    profile: dict[str, str],
    out_mp3: Path,
    out_wav: Path,
    elevenlabs_key: str,
    production_mode: str = "free_local",
    offline_mode: bool = False,
    project_id: str | None = None,
    scene_number: int | None = None,
) -> tuple[Path, dict[str, Any], str | None]:
    """Synthesize a single line honoring production_mode & offline_mode cost guards."""
    # Milestone H cost guard: ElevenLabs (paid) ONLY runs in premium mode when online.
    if elevenlabs_key and production_mode == "premium" and not offline_mode:
        info = ElevenLabsAudioProvider(api_key=elevenlabs_key).generate_narration(
            text=text,
            output_path=str(out_mp3),
            voice_preset=profile["voice_preset"],
            rate=profile["rate"],
            pitch=profile["pitch"],
        )
        if project_id:
            est_cost = round(len(text) * 0.0003, 4)
            log_provider_usage(
                project_id=project_id,
                provider="elevenlabs",
                domain="audio",
                model="eleven_multilingual_v2",
                scene_number=scene_number,
                duration_seconds=float(info.get("duration_seconds") or 0.0),
                estimated_cost_usd=est_cost,
                status=str(info.get("status") or "generated"),
            )
        return out_mp3, info, None

    prov = (profile.get("provider") or "edge_tts").strip().lower()
    if offline_mode or prov == "mock":
        info = MockAudioProvider().generate_narration(
            text=text,
            output_path=str(out_wav),
            voice_preset=profile["voice_preset"],
        )
        if offline_mode:
            info["message"] = "Offline mode active: generated local mock WAV narration."
        return out_wav, info, None

    try:
        info = EdgeTTSAudioProvider().generate_narration(
            text=text,
            output_path=str(out_mp3),
            voice_preset=profile["voice_preset"],
            rate=profile["rate"],
            pitch=profile["pitch"],
        )
        return out_mp3, info, None
    except Exception as exc:
        reason = str(exc)
        info = MockAudioProvider().generate_narration(
            text=text,
            output_path=str(out_wav),
            voice_preset=profile["voice_preset"],
        )
        info["fallback_reason"] = reason
        info["message"] = (
            f"edge-tts unavailable ({reason}); fell back to local mock WAV."
        )
        return out_wav, info, reason


def _synthesize_scene_audio_sync(
    project_id: str,
    scene: dict[str, Any],
    elevenlabs_key: str | None = None,
    *,
    offline_override: bool = False,
) -> dict[str, Any]:
    """Shared sync/batch scene audio generator honoring rate, pitch, pause, mode & offline guard."""
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id) or {}
    production_mode = str(project.get("production_mode") or "free_local").lower()
    offline_mode = bool(project.get("offline_mode")) or offline_override
    sn = int(scene["scene_number"])
    audio_dir = (project_dir / "audio").resolve()
    if project_dir not in audio_dir.parents:
        raise ValueError("Invalid audio path.")
    audio_dir.mkdir(parents=True, exist_ok=True)

    characters = list_characters(project_id)
    allowed_ids = scene.get("character_ids") if isinstance(scene.get("character_ids"), list) else None
    clean_el = (elevenlabs_key or "").strip()
    narration_text = scene.get("narration") or scene.get("title") or f"Scene {sn}"
    raw_pause = scene.get("dialogue_pause_seconds")
    pause_seconds = max(0.0, min(2.0, float(raw_pause) if raw_pause is not None else 0.25))

    dialogue_lines = parse_dialogue_lines(narration_text)
    speaker_lines = [e for e in dialogue_lines if e.get("speaker")]
    distinct_speakers = {str(e["speaker"]).lower() for e in speaker_lines}
    use_multi_speaker = len(speaker_lines) >= 2 or len(distinct_speakers) >= 2
    single_dialogue_line = (
        dialogue_lines[0]
        if (len(dialogue_lines) == 1 and dialogue_lines[0].get("speaker"))
        else None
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
                profile = resolve_voice_profile_for_speaker(
                    speaker,
                    characters,
                    allowed_character_ids=allowed_ids,
                )
                seg_path, seg_info, fb_reason = _synthesize_line_with_profile(
                    text=line_text,
                    profile=profile,
                    out_mp3=multi_tmp_dir / f"line_{idx:03d}.mp3",
                    out_wav=multi_tmp_dir / f"line_{idx:03d}.wav",
                    elevenlabs_key=clean_el,
                    production_mode=production_mode,
                    offline_mode=offline_mode,
                    project_id=project_id,
                    scene_number=sn,
                )
                segment_paths.append(str(seg_path))
                providers_used.append(str(seg_info.get("provider") or "mock"))
                if fb_reason:
                    fallback_reasons.append(fb_reason)

            mp3_output = (audio_dir / f"scene_{sn}.mp3").resolve()
            if audio_dir not in mp3_output.parents:
                raise ValueError("Invalid audio output path.")
            if segment_paths:
                concat_ok = concat_audio_segments(
                    segment_paths,
                    str(mp3_output),
                    pause_seconds=pause_seconds,
                )
                if concat_ok:
                    output_file = mp3_output
                    unique_providers = list(dict.fromkeys(providers_used))
                    primary_provider = (
                        unique_providers[0] if len(unique_providers) == 1 else "mixed"
                    )
                    audio_info = {
                        "status": "generated",
                        "provider": primary_provider,
                        "output_path": str(output_file),
                        "duration_seconds": probe_media_duration(output_file),
                        "size_bytes": output_file.stat().st_size,
                        "speakers_used": speakers_used,
                        "lines_count": len(segment_paths),
                        "pause_seconds": pause_seconds,
                        "message": (
                            f"Generated multi-speaker audio ({len(segment_paths)} lines across "
                            f"{len(speakers_used)} speaker(s), {pause_seconds:.2f}s pause) via {primary_provider}."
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
                        sn,
                    )
        finally:
            shutil.rmtree(multi_tmp_dir, ignore_errors=True)

    if audio_info is None or output_file is None:
        single_text = (
            str(single_dialogue_line["line"]).strip()
            if single_dialogue_line is not None
            else narration_text
        )
        single_profile = resolve_voice_profile_for_speaker(
            single_dialogue_line["speaker"] if single_dialogue_line is not None else None,
            characters,
            allowed_character_ids=allowed_ids,
        )
        out_mp3 = (audio_dir / f"scene_{sn}.mp3").resolve()
        out_wav = (audio_dir / f"scene_{sn}.wav").resolve()
        if audio_dir not in out_mp3.parents or audio_dir not in out_wav.parents:
            raise ValueError("Invalid audio output path.")
        output_file, audio_info, _ = _synthesize_line_with_profile(
            text=single_text,
            profile=single_profile,
            out_mp3=out_mp3,
            out_wav=out_wav,
            elevenlabs_key=clean_el,
            production_mode=production_mode,
            offline_mode=offline_mode,
            project_id=project_id,
            scene_number=sn,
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
        audio_info["duration_seconds"] = probe_media_duration(output_file)

    _remove_superseded_files(audio_dir, f"scene_{sn}", output_file, (".mp3", ".wav"))
    rel = output_file.relative_to(REPO_ROOT).as_posix()
    updated_scene = update_scene_audio(
        project_id=project_id,
        scene_number=sn,
        audio_path=rel,
        audio_duration_seconds=audio_info.get("duration_seconds"),
    )
    audio_info["output_path"] = rel
    return {"audio": audio_info, "scene": updated_scene}


@app.post("/projects/{project_id}/scenes/{scene_number}/audio")
async def generate_scene_audio(
    project_id: str,
    scene_number: int,
    x_elevenlabs_key: str | None = Header(default=None, alias="X-ElevenLabs-Key"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    _resolve_project_dir(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    scene = get_scene(project_id=project_id, scene_number=scene_number)
    if scene is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    offline_hdr = isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
    try:
        result = await asyncio.to_thread(
            _synthesize_scene_audio_sync,
            project_id,
            scene,
            x_elevenlabs_key,
            offline_override=offline_hdr,
        )
    except ValueError as exc:
        msg = str(exc)
        status = 502 if "ElevenLabs" in msg else 400
        raise HTTPException(status_code=status, detail=msg) from exc
    if result.get("scene") is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    return result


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
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        project = get_project(project_id)
        if project is None:
            raise HTTPException(
                status_code=404,
                detail=f"Project '{project_id}' not found.",
            )

        offline = bool(project.get("offline_mode")) or (
            isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
        )
        if offline:
            raise HTTPException(
                status_code=403,
                detail="Offline mode is active; Gemini Vision panel analysis is disabled.",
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
            raise HTTPException(
                status_code=502,
                detail=redact_secrets(str(exc), [clean_gemini_key]),
            ) from exc

        log_provider_usage(
            project_id=project_id,
            provider="gemini_vision",
            domain="vision",
            model="gemini_vision",
            scene_number=next_scene_number,
            duration_seconds=0.0,
            estimated_cost_usd=0.0,
            status="succeeded",
        )

        keyframes_dir = (project_dir / "keyframes").resolve()
        if project_dir not in keyframes_dir.parents:
            raise HTTPException(status_code=400, detail="Invalid keyframes path.")
        keyframes_dir.mkdir(parents=True, exist_ok=True)

        output_file = (keyframes_dir / f"scene_{next_scene_number}{ext}").resolve()
        if keyframes_dir not in output_file.parents:
            raise HTTPException(status_code=400, detail="Invalid panel output path.")

        output_file.write_bytes(image_bytes)
        relative_keyframe_path = output_file.relative_to(REPO_ROOT).as_posix()
        _archive_image_asset(
            project_id=project_id,
            src_file=output_file,
            source_type="panel",
            original_filename=safe_upload_name,
            label=f"Panel Scene {next_scene_number}",
        )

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
                "keyframe_source": "panel",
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
    _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    export_result = await asyncio.to_thread(_worker_export_project, project_id)
    updated_project = get_project(project_id) or project
    return {
        "export": export_result,
        "project": updated_project,
        "validation": export_result.get("validation"),
    }


@app.get("/projects/{project_id}/exports/credits.txt")
async def get_export_credits(project_id: str) -> Response:
    project_dir = _resolve_project_dir(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    credits_file = (project_dir / "exports" / "credits.txt").resolve()
    if project_dir not in credits_file.parents or not credits_file.is_file():
        text = _build_credits_text(list_audio_licenses(project_id))
        return Response(content=text, media_type="text/plain; charset=utf-8")
    return FileResponse(credits_file, media_type="text/plain; charset=utf-8")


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


# ===========================================================================
# Milestone B — Workflow, Scene Management, Shots, Batch Jobs & Readiness
# ===========================================================================


class SceneCreateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    narration: str = ""
    visual_prompt: str = ""
    camera_angle: str = "medium shot"
    duration_seconds: int = Field(default=5, ge=1, le=60)
    character_ids: list[int] | None = None


class SceneUpdateRequest(BaseModel):
    title: str | None = None
    narration: str | None = None
    visual_prompt: str | None = None
    camera_angle: str | None = None
    duration_seconds: int | None = Field(default=None, ge=1, le=60)
    character_ids: list[int] | None = None
    effects: dict[str, Any] | None = None
    dialogue_pause_seconds: float | None = Field(default=None, ge=0.0, le=2.0)
    music_path: str | None = None
    music_volume: float | None = Field(default=None, ge=0.0, le=1.0)


class SceneReorderRequest(BaseModel):
    scene_numbers: list[int] | None = None
    scene_ids: list[int] | None = None


class ShotCreateRequest(BaseModel):
    description: str = ""
    camera_angle: str = "medium shot"
    camera_movement: str = "zoom_in"
    duration_seconds: float = Field(default=3.0, ge=0.5, le=60.0)
    dialogue_text: str | None = None
    transition: str = "cut"
    effects: dict[str, Any] | None = None


class ShotUpdateRequest(BaseModel):
    description: str | None = None
    camera_angle: str | None = None
    camera_movement: str | None = None
    duration_seconds: float | None = Field(default=None, ge=0.5, le=60.0)
    dialogue_text: str | None = None
    transition: str | None = None
    effects: dict[str, Any] | None = None


class ShotReorderRequest(BaseModel):
    shot_ids: list[int] = Field(..., min_length=1)


class JobCreateRequest(BaseModel):
    job_type: str = Field(..., min_length=1)
    scene_number: int | None = None
    scene_numbers: list[int] | None = None
    replace_svg: bool = False


class PreviewOpenRequest(BaseModel):
    relative_path: str = Field(..., min_length=1)


def _validate_audio_upload_bytes(data: bytes, ext: str) -> tuple[bool, str]:
    if not data:
        return False, "Uploaded audio file is empty (0 bytes)."
    if ext.lower() == ".wav":
        if not (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"):
            return False, "Uploaded file is not a valid WAV audio file."
        return True, ""
    if ext.lower() == ".mp3":
        if not (data[:3] == b"ID3" or (len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)):
            return False, "Uploaded file is not a valid MP3 audio file."
        return True, ""
    return False, f"Unsupported audio extension: {ext}"


def _atomic_write_bytes(target: Path, data: bytes, prefix: str = ".tmp_") -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=prefix,
        suffix=target.suffix,
        dir=str(target.parent),
        delete=False,
    ) as tmp_file:
        tmp_path = Path(tmp_file.name)
        tmp_file.write(data)
    try:
        os.replace(tmp_path, target)
    except PermissionError:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _validate_preview_path(project_id: str, relative_path: str) -> Path:
    """Strictly confine a previewable relative path inside storage/projects/{project_id}/."""
    project_dir = _resolve_project_dir(project_id)
    cleaned = (relative_path or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="relative_path must not be empty.")
    repo_root = REPO_ROOT.resolve()
    candidate = (repo_root / cleaned).resolve()
    if project_dir not in candidate.parents:
        raise HTTPException(
            status_code=400,
            detail="Preview path must stay inside the project folder.",
        )
    if candidate.suffix.lower() not in PREVIEW_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Preview not allowed for file type '{candidate.suffix}'.",
        )
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Preview file not found on disk.")
    return candidate


def _scene_character_summaries(project_id: str, scene: dict[str, Any]) -> list[str]:
    characters = list_characters(project_id)
    assigned = scene.get("character_ids")
    if isinstance(assigned, list) and assigned:
        allowed = {int(cid) for cid in assigned}
        characters = [c for c in characters if int(c["id"]) in allowed]
    return [summary for c in characters if (summary := _format_character_summary(c))]


def _compute_project_readiness(project_id: str) -> dict[str, Any]:
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

    repo_root = REPO_ROOT.resolve()
    scenes = list_scenes(project_id)
    all_shots = list_project_shots(project_id)
    shots_by_scene: dict[int, list[dict[str, Any]]] = {}
    for shot in all_shots:
        shots_by_scene.setdefault(int(shot["scene_id"]), []).append(shot)

    jobs = list_jobs(project_id)
    failed_jobs = [j for j in jobs if j["status"] in {"failed", "interrupted"}]
    active_jobs = [j for j in jobs if j["status"] in {"queued", "running"}]

    scene_reports: list[dict[str, Any]] = []
    warnings: list[str] = []
    blockers: list[str] = []
    ready_clips = 0
    stale_clips = 0
    missing_assets_count = 0

    for scene in scenes:
        sn = int(scene["scene_number"])
        sid = int(scene["id"])
        scene_shots = shots_by_scene.get(sid, [])
        missing_disk_files: list[str] = []

        kf_raw = scene.get("keyframe_path")
        kf_exists = False
        is_svg = False
        if kf_raw:
            kf_path = (repo_root / str(kf_raw)).resolve()
            if repo_root in kf_path.parents and kf_path.is_file() and kf_path.stat().st_size > 0:
                kf_exists = True
                is_svg = kf_path.suffix.lower() == ".svg"
            else:
                missing_disk_files.append(str(kf_raw))

        audio_raw = scene.get("audio_path")
        audio_exists = False
        if audio_raw:
            audio_path = (repo_root / str(audio_raw)).resolve()
            if repo_root in audio_path.parents and audio_path.is_file() and audio_path.stat().st_size > 0:
                audio_exists = True
            else:
                missing_disk_files.append(str(audio_raw))

        clip_raw = scene.get("clip_path")
        clip_exists = False
        if clip_raw:
            clip_path = (repo_root / str(clip_raw)).resolve()
            if repo_root in clip_path.parents and clip_path.is_file() and clip_path.stat().st_size > 0:
                clip_exists = True
            else:
                missing_disk_files.append(str(clip_raw))

        clip_stale = bool(scene.get("clip_stale"))
        if clip_exists and not clip_stale:
            ready_clips += 1
        if clip_exists and clip_stale:
            stale_clips += 1
            warnings.append(f"Scene {sn} clip is outdated and should be re-rendered.")

        if not kf_exists and not scene_shots:
            missing_assets_count += 1
            warnings.append(f"Scene {sn} is missing a keyframe image.")
        if is_svg:
            warnings.append(f"Scene {sn} uses a legacy SVG keyframe (regenerate PNG to render).")
        if not audio_exists:
            missing_assets_count += 1
            warnings.append(f"Scene {sn} has no generated narration audio.")
        if missing_disk_files:
            missing_assets_count += len(missing_disk_files)
            warnings.append(f"Scene {sn} references missing/empty file(s) on disk.")

        a_dur = scene.get("audio_duration_seconds")
        c_dur = scene.get("clip_duration_seconds")
        baseline = float(c_dur) if c_dur is not None else float(scene.get("duration_seconds") or 0)
        audio_longer = bool(a_dur is not None and float(a_dur) > baseline + 0.05)
        if audio_longer:
            warnings.append(
                f"Scene {sn} audio ({float(a_dur):.1f}s) exceeds clip ({baseline:.1f}s); export will hold last frame."
            )

        scene_reports.append(
            {
                "scene_number": sn,
                "title": scene.get("title") or f"Scene {sn}",
                "has_keyframe": kf_exists,
                "is_svg_keyframe": is_svg,
                "has_audio": audio_exists,
                "has_clip": clip_exists,
                "clip_stale": clip_stale,
                "audio_longer_than_clip": audio_longer,
                "shot_count": len(scene_shots),
                "missing_disk_files": missing_disk_files,
            }
        )

    if not scenes:
        blockers.append("Project has no scenes yet.")
    if ready_clips + stale_clips == 0:
        blockers.append("No rendered scene clips exist yet.")
    if active_jobs:
        warnings.append(f"{len(active_jobs)} background job(s) currently queued or running.")
    if failed_jobs:
        warnings.append(f"{len(failed_jobs)} job(s) failed or were interrupted.")
    if project.get("export_stale") and project.get("final_video_path"):
        warnings.append("Final export is outdated since the last project change.")

    return {
        "project_id": project_id,
        "total_scenes": len(scenes),
        "ready_clips": ready_clips,
        "stale_clips": stale_clips,
        "missing_assets_count": missing_assets_count,
        "failed_jobs_count": len(failed_jobs),
        "active_jobs_count": len(active_jobs),
        "export_stale": bool(project.get("export_stale")),
        "has_final_video": bool(project.get("final_video_path")),
        "can_export": len(blockers) == 0,
        "blockers": blockers,
        "warnings": warnings,
        "scenes": scene_reports,
    }


def _reorder_scene_files_two_phase(
    project_id: str,
    scenes: list[dict[str, Any]],
    new_order: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Two-phase temp rename so swapping scene numbers never overwrites files on Windows."""
    repo_root = REPO_ROOT.resolve()
    project_dir = _resolve_project_dir(project_id)
    token = uuid.uuid4().hex[:8]
    staged_moves: list[tuple[Path, Path]] = []
    final_moves: list[tuple[Path, Path]] = []
    updates: list[dict[str, Any]] = []

    try:
        for new_num, scene in enumerate(new_order, start=1):
            old_num = int(scene["scene_number"])
            new_paths = {
                "keyframe_path": scene.get("keyframe_path"),
                "clip_path": scene.get("clip_path"),
                "audio_path": scene.get("audio_path"),
            }
            if old_num != new_num:
                for field in ("keyframe_path", "clip_path", "audio_path"):
                    raw_path = scene.get(field)
                    if not raw_path:
                        continue
                    src = (repo_root / str(raw_path)).resolve()
                    if project_dir not in src.parents or not src.is_file():
                        continue
                    tmp = (src.parent / f".reorder_{token}_{new_num}{src.suffix}").resolve()
                    dst = (src.parent / f"scene_{new_num}{src.suffix}").resolve()
                    if project_dir not in dst.parents:
                        continue
                    os.replace(src, tmp)
                    staged_moves.append((src, tmp))
                    final_moves.append((tmp, dst))
                    new_paths[field] = dst.relative_to(REPO_ROOT).as_posix()

            updates.append(
                {
                    "id": int(scene["id"]),
                    "new_scene_number": new_num,
                    **new_paths,
                }
            )

        for tmp, dst in final_moves:
            os.replace(tmp, dst)
        return updates
    except PermissionError as exc:
        for src, tmp in reversed(staged_moves):
            try:
                if tmp.exists():
                    os.replace(tmp, src)
            except OSError:
                pass
        raise HTTPException(
            status_code=409,
            detail=f"Cannot reorder scenes because a media file is open in another app: {exc}",
        ) from exc


# --- Task B1: Uploads & Project Music ---


@app.get("/projects/{project_id}/uploads")
async def list_project_uploads(project_id: str) -> list[dict[str, Any]]:
    project_dir = _resolve_project_dir(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if not project_dir.exists():
        return []

    uploads: list[dict[str, Any]] = []
    for entry in sorted(project_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not entry.is_file() or entry.name.startswith("."):
            continue
        stat = entry.stat()
        uploads.append(
            {
                "project_id": project_id,
                "filename": entry.name,
                "path": entry.relative_to(REPO_ROOT).as_posix(),
                "size_bytes": stat.st_size,
                "extension": entry.suffix.lower().lstrip("."),
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            }
        )
    return uploads


@app.post("/projects/{project_id}/music/upload")
async def upload_project_music(
    project_id: str,
    file: UploadFile = File(...),
    volume: float = Form(default=0.15),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        if get_project(project_id) is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded music file must have a filename.")
        ext = Path(file.filename).suffix.lower()
        if ext not in AUDIO_UPLOAD_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .mp3 and .wav music files are allowed.")
        data = await file.read()
        ok, reason = _validate_audio_upload_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)

        music_dir = (project_dir / "music").resolve()
        if project_dir not in music_dir.parents:
            raise HTTPException(status_code=400, detail="Invalid music path.")
        output_file = (music_dir / f"background{ext}").resolve()
        try:
            _atomic_write_bytes(output_file, data, prefix=".music_")
        except PermissionError as exc:
            raise HTTPException(
                status_code=409,
                detail="Cannot overwrite background music because it is open in another app.",
            ) from exc

        _remove_superseded_files(music_dir, "background", output_file, (".mp3", ".wav"))
        rel_path = output_file.relative_to(REPO_ROOT).as_posix()
        updated = update_project_music(project_id, rel_path, music_volume=volume)
        return {"project": updated, "music_path": rel_path}
    finally:
        await file.close()


@app.delete("/projects/{project_id}/music")
async def remove_project_music(project_id: str) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    raw_music = project.get("music_path")
    if raw_music:
        candidate = (REPO_ROOT.resolve() / str(raw_music)).resolve()
        if project_dir in candidate.parents and candidate.is_file():
            try:
                candidate.unlink()
            except OSError as exc:
                logger.warning("Failed removing background music %s: %s", raw_music, exc)
    updated = update_project_music(project_id, None)
    return {"project": updated, "removed": True}


# --- Task B2: Scene Management ---


@app.post("/projects/{project_id}/scenes", status_code=201)
async def create_manual_scene(
    project_id: str,
    payload: SceneCreateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    existing = list_scenes(project_id)
    next_num = max((int(s.get("scene_number") or 0) for s in existing), default=0) + 1
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Scene title must not be empty.")
    return append_scene(
        project_id,
        {
            "scene_number": next_num,
            "title": title,
            "narration": payload.narration.strip(),
            "visual_prompt": payload.visual_prompt.strip() or title,
            "camera_angle": payload.camera_angle.strip() or "medium shot",
            "duration_seconds": payload.duration_seconds,
            "character_ids": payload.character_ids,
        },
    )


@app.patch("/projects/{project_id}/scenes/{scene_number}")
async def edit_project_scene(
    project_id: str,
    scene_number: int,
    payload: SceneUpdateRequest,
) -> dict[str, Any]:
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates:
        if updates["title"] is None or not str(updates["title"]).strip():
            raise HTTPException(status_code=400, detail="Scene title must not be empty.")
        updates["title"] = str(updates["title"]).strip()
    if "effects" in updates and updates["effects"] is not None:
        ok, reason = validate_vfx_effects(updates["effects"])
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
    updated = update_scene(project_id, scene_number, **updates)
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    return updated


@app.post("/projects/{project_id}/scenes/{scene_number}/duplicate", status_code=201)
async def duplicate_project_scene(
    project_id: str,
    scene_number: int,
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    source = get_scene(project_id, scene_number)
    if source is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scene {scene_number} not found in project '{project_id}'.",
        )
    existing = list_scenes(project_id)
    next_num = max((int(s.get("scene_number") or 0) for s in existing), default=0) + 1

    copied_kf_rel: str | None = None
    raw_kf = source.get("keyframe_path")
    if raw_kf:
        src_kf = (REPO_ROOT.resolve() / str(raw_kf)).resolve()
        if project_dir in src_kf.parents and src_kf.is_file():
            kf_dir = (project_dir / "keyframes").resolve()
            kf_dir.mkdir(parents=True, exist_ok=True)
            dst_kf = (kf_dir / f"scene_{next_num}{src_kf.suffix}").resolve()
            shutil.copy2(src_kf, dst_kf)
            copied_kf_rel = dst_kf.relative_to(REPO_ROOT).as_posix()

    return append_scene(
        project_id,
        {
            "scene_number": next_num,
            "title": f"{source['title']} (Copy)",
            "narration": source["narration"],
            "visual_prompt": source["visual_prompt"],
            "camera_angle": source["camera_angle"],
            "duration_seconds": source["duration_seconds"],
            "keyframe_path": copied_kf_rel,
            "clip_path": None,
            "audio_path": None,
            "character_ids": source.get("character_ids"),
        },
    )


@app.post("/projects/{project_id}/scenes/reorder")
async def reorder_project_scenes(
    project_id: str,
    payload: SceneReorderRequest,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    scenes = list_scenes(project_id)
    if not scenes:
        return []

    if payload.scene_ids:
        by_id = {int(s["id"]): s for s in scenes}
        if sorted(payload.scene_ids) != sorted(by_id.keys()):
            raise HTTPException(
                status_code=400,
                detail="scene_ids must be an exact permutation of the project's scenes.",
            )
        new_order = [by_id[int(sid)] for sid in payload.scene_ids]
    elif payload.scene_numbers:
        by_num = {int(s["scene_number"]): s for s in scenes}
        if sorted(payload.scene_numbers) != sorted(by_num.keys()):
            raise HTTPException(
                status_code=400,
                detail="scene_numbers must be an exact permutation of the project's scenes.",
            )
        new_order = [by_num[int(sn)] for sn in payload.scene_numbers]
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide scene_numbers or scene_ids to reorder scenes.",
        )

    updates = _reorder_scene_files_two_phase(project_id, scenes, new_order)
    return apply_scene_reorder(project_id, updates)


# --- Task B3: Shot Management ---


@app.get("/projects/{project_id}/scenes/{scene_number}/shots")
async def get_scene_shots(project_id: str, scene_number: int) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    scene = get_scene(project_id, scene_number)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    return list_shots(int(scene["id"]))


@app.post("/projects/{project_id}/scenes/{scene_number}/shots", status_code=201)
async def create_scene_shot(
    project_id: str,
    scene_number: int,
    payload: ShotCreateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    scene = get_scene(project_id, scene_number)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    movement = payload.camera_movement.strip().lower()
    if movement not in SUPPORTED_CAMERA_MOVEMENTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported camera_movement. Allowed: {', '.join(SUPPORTED_CAMERA_MOVEMENTS)}.",
        )
    transition = payload.transition.strip().lower()
    if transition not in SUPPORTED_TRANSITIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported transition. Allowed: {', '.join(SUPPORTED_TRANSITIONS)}.",
        )
    if payload.effects:
        ok, reason = validate_vfx_effects(payload.effects)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
    return add_shot(
        project_id=project_id,
        scene_id=int(scene["id"]),
        description=payload.description.strip(),
        camera_angle=payload.camera_angle.strip() or "medium shot",
        camera_movement=movement,
        duration_seconds=payload.duration_seconds,
        dialogue_text=_clean_optional_text(payload.dialogue_text),
        transition=transition,
        effects=payload.effects,
    )


@app.patch("/projects/{project_id}/shots/{shot_id}")
async def edit_shot(
    project_id: str,
    shot_id: int,
    payload: ShotUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    updates = payload.model_dump(exclude_unset=True)
    if "camera_movement" in updates and updates["camera_movement"] is not None:
        mv = str(updates["camera_movement"]).strip().lower()
        if mv not in SUPPORTED_CAMERA_MOVEMENTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported camera_movement. Allowed: {', '.join(SUPPORTED_CAMERA_MOVEMENTS)}.",
            )
        updates["camera_movement"] = mv
    if "transition" in updates and updates["transition"] is not None:
        tr = str(updates["transition"]).strip().lower()
        if tr not in SUPPORTED_TRANSITIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported transition. Allowed: {', '.join(SUPPORTED_TRANSITIONS)}.",
            )
        updates["transition"] = tr
    if "effects" in updates and updates["effects"] is not None:
        ok, reason = validate_vfx_effects(updates["effects"])
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
    updated = update_shot(project_id, shot_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")
    return updated


@app.delete("/projects/{project_id}/shots/{shot_id}")
async def remove_shot(project_id: str, shot_id: int) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    deleted = delete_shot(project_id, shot_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")
    repo_root = REPO_ROOT.resolve()
    for field in ("keyframe_path", "clip_path", "sfx_path"):
        raw = deleted.get(field)
        if not raw:
            continue
        try:
            cand = (repo_root / str(raw)).resolve()
            if project_dir in cand.parents and cand.is_file():
                cand.unlink()
        except OSError as exc:
            logger.warning("Failed removing shot file '%s': %s", raw, exc)
    return {"deleted": True, "shot_id": shot_id}


@app.post("/projects/{project_id}/scenes/{scene_number}/shots/reorder")
async def reorder_scene_shots(
    project_id: str,
    scene_number: int,
    payload: ShotReorderRequest,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    scene = get_scene(project_id, scene_number)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    existing = list_shots(int(scene["id"]))
    existing_ids = {int(s["id"]) for s in existing}
    if sorted(payload.shot_ids) != sorted(existing_ids):
        raise HTTPException(
            status_code=400,
            detail="shot_ids must be an exact permutation of the scene's shots.",
        )
    return reorder_shots(project_id, int(scene["id"]), payload.shot_ids)


@app.post("/projects/{project_id}/shots/{shot_id}/keyframe")
async def generate_shot_keyframe(project_id: str, shot_id: int) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    shot = get_shot(project_id, shot_id)
    if shot is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")

    shots_dir = (project_dir / "shots").resolve()
    shots_dir.mkdir(parents=True, exist_ok=True)
    preferred_ext = ".png" if check_ffmpeg_available() else ".svg"
    output_file = (shots_dir / f"shot_{shot_id}{preferred_ext}").resolve()

    provider = MockImageProvider()
    actual_path_str = await asyncio.to_thread(
        provider.generate_keyframe,
        prompt=shot.get("description") or f"Shot {shot.get('shot_number')}",
        output_path=str(output_file),
        character_descriptions=[c["name"] for c in list_characters(project_id) if c.get("name")],
        style_label=str(project.get("style") or "ANIME"),
    )
    actual_file = Path(actual_path_str).resolve()
    _remove_superseded_files(shots_dir, f"shot_{shot_id}", actual_file, (".png", ".jpg", ".jpeg", ".svg"))
    rel = actual_file.relative_to(REPO_ROOT).as_posix()
    _archive_image_asset(
        project_id=project_id,
        src_file=actual_file,
        source_type="mock_placeholder",
        original_filename=actual_file.name,
        label=f"Mock Shot {shot.get('shot_number') or shot_id}",
    )
    updated = update_shot_keyframe(project_id, shot_id, rel, keyframe_source="mock_placeholder")
    return updated or shot


@app.post("/projects/{project_id}/shots/{shot_id}/keyframe/upload")
async def upload_shot_keyframe(
    project_id: str,
    shot_id: int,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        if get_shot(project_id, shot_id) is None:
            raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")
        ext = Path(file.filename).suffix.lower()
        if ext not in KEYFRAME_IMAGE_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .png, .jpg, and .jpeg images are allowed.")
        data = await file.read()
        ok, reason = validate_image_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)

        shots_dir = (project_dir / "shots").resolve()
        output_file = (shots_dir / f"shot_{shot_id}{ext}").resolve()
        try:
            _atomic_write_bytes(output_file, data, prefix=".shot_kf_")
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail="Shot keyframe file is locked.") from exc
        _remove_superseded_files(shots_dir, f"shot_{shot_id}", output_file, (".png", ".jpg", ".jpeg", ".svg"))
        rel = output_file.relative_to(REPO_ROOT).as_posix()
        _archive_image_asset(
            project_id=project_id,
            src_file=output_file,
            source_type="imported",
            original_filename=Path(file.filename).name,
            label=f"Shot {shot_id} Keyframe",
        )
        return update_shot_keyframe(project_id, shot_id, rel, keyframe_source="imported")  # type: ignore[return-value]
    finally:
        await file.close()


@app.post("/projects/{project_id}/shots/{shot_id}/sfx/upload")
async def upload_shot_sfx(
    project_id: str,
    shot_id: int,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        if get_shot(project_id, shot_id) is None:
            raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded SFX file must have a filename.")
        ext = Path(file.filename).suffix.lower()
        if ext not in AUDIO_UPLOAD_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .mp3 and .wav SFX files are allowed.")
        data = await file.read()
        ok, reason = _validate_audio_upload_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)

        shots_dir = (project_dir / "shots").resolve()
        output_file = (shots_dir / f"shot_{shot_id}_sfx{ext}").resolve()
        try:
            _atomic_write_bytes(output_file, data, prefix=".shot_sfx_")
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail="Shot SFX file is locked.") from exc
        _remove_superseded_files(shots_dir, f"shot_{shot_id}_sfx", output_file, (".mp3", ".wav"))
        rel = output_file.relative_to(REPO_ROOT).as_posix()
        return update_shot_sfx(project_id, shot_id, rel)  # type: ignore[return-value]
    finally:
        await file.close()


@app.post("/projects/{project_id}/shots/{shot_id}/render")
async def render_single_shot(project_id: str, shot_id: int) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    shot = get_shot(project_id, shot_id)
    if shot is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")
    raw_kf = shot.get("keyframe_path")
    if not raw_kf:
        raise HTTPException(status_code=400, detail="Shot has no keyframe yet.")
    repo_root = REPO_ROOT.resolve()
    kf_file = (repo_root / str(raw_kf)).resolve()
    if repo_root not in kf_file.parents or not kf_file.is_file():
        raise HTTPException(status_code=404, detail="Shot keyframe file not found on disk.")
    sfx_file: str | None = None
    if shot.get("sfx_path"):
        cand = (repo_root / str(shot["sfx_path"])).resolve()
        if repo_root in cand.parents and cand.is_file():
            sfx_file = str(cand)

    shots_dir = (project_dir / "shots").resolve()
    shots_dir.mkdir(parents=True, exist_ok=True)
    output_file = (shots_dir / f"shot_{shot_id}.mp4").resolve()
    project = get_project(project_id) or {}
    render_result = await asyncio.to_thread(
        render_scene_clip,
        keyframe_path=str(kf_file),
        output_path=str(output_file),
        duration_seconds=float(shot.get("duration_seconds") or 3.0),
        camera_movement=str(shot.get("camera_movement") or "zoom_in"),
        sfx_path=sfx_file,
        transition=str(shot.get("transition") or "cut"),
        effects=shot.get("effects"),
        aspect_ratio=str(project.get("aspect_ratio") or "16:9"),
    )
    updated_shot = shot
    if render_result.get("rendered"):
        rel = output_file.relative_to(REPO_ROOT).as_posix()
        saved = update_shot_clip(project_id, shot_id, rel)
        if saved is not None:
            updated_shot = saved
        render_result["output_path"] = rel
    return {"render": render_result, "shot": updated_shot}


@app.get("/projects/{project_id}/shots/media/{filename}")
async def get_shot_media(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_filename = _validate_filename(filename)
    shots_dir = (project_dir / "shots").resolve()
    target_file = (shots_dir / safe_filename).resolve()
    if shots_dir not in target_file.parents or not target_file.is_file():
        raise HTTPException(status_code=404, detail=f"Shot media '{safe_filename}' not found.")
    suffix = target_file.suffix.lower()
    media_type = {
        ".svg": "image/svg+xml",
        ".mp4": "video/mp4",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
    }.get(suffix) or (mimetypes.guess_type(str(target_file))[0] or "application/octet-stream")
    return FileResponse(target_file, media_type=media_type)


# --- Task B4 & B5: Batch Processing & Persistent Job Queue ---


def _worker_generate_keyframe(project_id: str, scene: dict[str, Any]) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id) or {}
    sn = int(scene["scene_number"])
    kf_dir = (project_dir / "keyframes").resolve()
    kf_dir.mkdir(parents=True, exist_ok=True)
    preferred_ext = ".png" if check_ffmpeg_available() else ".svg"
    output_file = (kf_dir / f"scene_{sn}{preferred_ext}").resolve()
    provider = MockImageProvider()
    actual_str = provider.generate_keyframe(
        prompt=scene.get("visual_prompt") or scene.get("title") or f"Scene {sn}",
        output_path=str(output_file),
        character_descriptions=_scene_character_summaries(project_id, scene),
        style_label=str(project.get("style") or "ANIME"),
    )
    actual_file = Path(actual_str).resolve()
    _remove_superseded_files(kf_dir, f"scene_{sn}", actual_file, (".png", ".jpg", ".jpeg", ".svg"))
    rel = actual_file.relative_to(REPO_ROOT).as_posix()
    _archive_image_asset(
        project_id=project_id,
        src_file=actual_file,
        source_type="mock_placeholder",
        original_filename=actual_file.name,
        label=f"Mock Scene {sn}",
    )
    return update_scene_keyframe(project_id, sn, rel, keyframe_source="mock_placeholder") or scene


def _worker_generate_audio(
    project_id: str,
    scene: dict[str, Any],
    elevenlabs_key: str | None = None,
) -> dict[str, Any]:
    return _synthesize_scene_audio_sync(project_id, scene, elevenlabs_key=elevenlabs_key)


def _worker_render_scene(
    project_id: str,
    scene: dict[str, Any],
    runway_key: str | None = None,
    on_process: Any = None,
    confirm_paid: bool = False,
    runway_model: str | None = None,
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    repo_root = REPO_ROOT.resolve()
    sn = int(scene["scene_number"])
    clips_dir = (project_dir / "clips").resolve()
    clips_dir.mkdir(parents=True, exist_ok=True)
    out_file = (clips_dir / f"scene_{sn}.mp4").resolve()

    scene_shots = list_shots(int(scene["id"])) if scene.get("id") is not None else []
    if scene_shots:
        resolved_shots: list[dict[str, Any]] = []
        for s in scene_shots:
            sc = dict(s)
            for field in ("keyframe_path", "sfx_path"):
                if sc.get(field):
                    cand = (repo_root / str(sc[field])).resolve()
                    sc[field] = str(cand) if repo_root in cand.parents else None
            resolved_shots.append(sc)
        render_res = render_shots_to_scene_clip(resolved_shots, str(out_file), on_process=on_process)
    else:
        raw_kf = scene.get("keyframe_path")
        if not raw_kf:
            return {"status": "missing_keyframe", "rendered": False, "message": f"Scene {sn} has no keyframe."}
        kf_file = (repo_root / str(raw_kf)).resolve()
        if repo_root not in kf_file.parents or not kf_file.is_file():
            return {"status": "missing_keyframe", "rendered": False, "message": f"Scene {sn} keyframe missing."}
        planned = float(scene.get("duration_seconds") or 5)
        a_dur = None
        if scene.get("audio_path"):
            a_cand = (repo_root / str(scene["audio_path"])).resolve()
            if repo_root in a_cand.parents and a_cand.is_file():
                a_dur = probe_media_duration(a_cand)
        eff = max(planned, (a_dur + 0.15) if a_dur else 0.0)
        eff = max(1.0, min(60.0, eff))
        project = get_project(project_id) or {}
        mode = str(project.get("production_mode") or "free_local").lower()
        aspect_ratio = str(project.get("aspect_ratio") or "16:9")
        offline = bool(project.get("offline_mode"))
        # Background batch jobs never silently invoke billed APIs unless mode is premium,
        # offline_mode is disabled, explicit confirmation is provided, and budget allows.
        if (
            not offline
            and mode == "premium"
            and (runway_key or "").strip()
            and kf_file.suffix.lower() in KEYFRAME_IMAGE_EXTENSIONS
        ):
            selected_runway_model = _resolve_runway_model(runway_model)
            rw = RunwayVideoProvider(
                api_key=runway_key.strip(),  # type: ignore[union-attr]
                model=selected_runway_model,
            )
            est = rw.estimate_cost(eff, aspect_ratio)
            if not confirm_paid:
                return {
                    "status": "approval_required",
                    "rendered": False,
                    "provider": "runway",
                    "estimate": est,
                    "message": "Paid Runway render in background job requires explicit confirmation (confirm_paid=true).",
                }
            budget_limit = project.get("budget_limit_usd")
            if budget_limit is not None:
                spent = float(get_provider_usage_summary(project_id).get("total_estimated_usd") or 0.0)
                if spent + float(est["estimated_usd"]) > float(budget_limit):
                    return {
                        "status": "budget_exceeded",
                        "rendered": False,
                        "provider": "runway",
                        "estimate": est,
                        "spent_usd": round(spent, 4),
                        "budget_limit_usd": float(budget_limit),
                        "message": (
                            f"Project budget limit (${float(budget_limit):.2f} USD) would be exceeded "
                            f"(spent ${spent:.2f} + est. ${est['estimated_usd']:.2f})."
                        ),
                    }
            bundle, compiled_prompt, _req, validation = _compile_scene_render_context(
                project_id=project_id,
                scene=scene,
                provider_id="runway",
                keyframe_path=str(kf_file),
                duration_seconds=eff,
                aspect_ratio=aspect_ratio,
            )
            staging_dir = _resolve_staging_dir(project_dir)
            staging_dir.mkdir(parents=True, exist_ok=True)
            stage_tag = uuid.uuid4().hex[:8]
            staged_file = (staging_dir / f"scene_{sn}_{stage_tag}.mp4").resolve()
            if staging_dir not in staged_file.parents:
                return {"status": "invalid_path", "rendered": False, "message": "Invalid staging path."}
            render_res = rw.generate_clip(
                keyframe_path=str(kf_file),
                prompt_text=compiled_prompt[:2048],
                output_path=str(staged_file),
                duration=int(math.ceil(eff)),
                aspect_ratio=aspect_ratio,
            )
            log_provider_usage(
                project_id=project_id,
                provider="runway",
                domain="video",
                model=rw.model,
                scene_number=sn,
                duration_seconds=float(est["duration_seconds"]),
                estimated_cost_usd=float(est["estimated_usd"]),
                status=str(render_res.get("status") or "attempted"),
            )
            render_res["model"] = rw.model
            render_res["character_memory_used"] = bool(bundle["characters"])
            render_res["character_count"] = len(bundle["characters"])
            render_res["reference_bundle_warnings"] = bundle["warnings"]
            render_res["validation"] = validation
            render_res["provider_note"] = (
                "Compiled character memory prompt guidance sent; Runway image_to_video consumes 1 keyframe image only."
                if bundle["characters"]
                else "Single-keyframe Runway image_to_video render."
            )
            if render_res.get("rendered"):
                staged_rel = staged_file.relative_to(REPO_ROOT).as_posix()
                staged_dur = render_res.get("duration_seconds") or probe_media_duration(staged_file)
                _write_staged_clip_meta(
                    staging_dir=staging_dir,
                    scene_number=sn,
                    filename=staged_file.name,
                    provider="runway",
                    model=rw.model,
                    estimated_cost_usd=float(est["estimated_usd"]),
                    duration_seconds=staged_dur,
                    task_id=render_res.get("task_id"),
                )
                render_res["staged"] = True
                render_res["staged_filename"] = staged_file.name
                render_res["output_path"] = staged_rel
                render_res["status"] = "staged_pending_approval"
                render_res["message"] = (
                    "Paid Runway clip staged for preview. Accept to replace the active scene clip or Reject to discard."
                )
        else:
            bundle, _compiled_prompt, _req, validation = _compile_scene_render_context(
                project_id=project_id,
                scene=scene,
                provider_id="ffmpeg",
                keyframe_path=str(kf_file),
                duration_seconds=eff,
                aspect_ratio=aspect_ratio,
            )
            render_res = render_scene_clip(
                str(kf_file),
                str(out_file),
                duration_seconds=eff,
                effects=scene.get("effects") if isinstance(scene.get("effects"), dict) else None,
                aspect_ratio=aspect_ratio,
                on_process=on_process,
            )
            render_res["character_memory_used"] = False
            render_res["character_count"] = len(bundle["characters"])
            render_res["character_memory_warnings"] = (
                list(bundle["warnings"]) + list(validation["warnings"])
            )
            render_res["validation"] = validation
            render_res["animation_note"] = (
                "Local FFmpeg Ken Burns animates a static keyframe image only (not AI character video generation)."
            )

    if render_res.get("rendered") and not render_res.get("staged"):
        rel = out_file.relative_to(REPO_ROOT).as_posix()
        dur = render_res.get("duration_seconds") or probe_media_duration(out_file)
        update_scene_clip(project_id, sn, rel, clip_duration_seconds=dur)
        render_res["output_path"] = rel
    return render_res


def _worker_export_project(
    project_id: str,
    on_process: Any = None,
    progress_cb: Any = None,
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id) or {}
    repo_root = REPO_ROOT.resolve()
    all_sfx = list_sfx_events(project_id)
    raw_scenes = list_scenes(project_id)
    resolved_scenes: list[dict[str, Any]] = []
    for scene in raw_scenes:
        entry = dict(scene)
        sn = int(entry.get("scene_number") or 0)
        for field in ("clip_path", "audio_path"):
            raw = entry.get(field)
            if raw:
                cand = (repo_root / str(raw)).resolve()
                entry[field] = str(cand) if repo_root in cand.parents else None
        entry["sfx_events"] = _resolve_scene_sfx_events(all_sfx, sn, repo_root)
        resolved_scenes.append(entry)
    music_file: str | None = None
    if project.get("music_path"):
        cand = (repo_root / str(project["music_path"])).resolve()
        if repo_root in cand.parents and cand.is_file():
            music_file = str(cand)
    exports_dir = (project_dir / "exports").resolve()
    exports_dir.mkdir(parents=True, exist_ok=True)
    out_file = (exports_dir / "final.mp4").resolve()

    cues = list_subtitles(project_id)
    sub_style = normalize_subtitle_style(project.get("subtitle_style"))
    res_str = str(project.get("export_resolution") or "1280x720")
    out_w, out_h = parse_resolution(res_str)
    sub_mode = str(project.get("subtitle_mode") or "none").lower()
    srt_file: Path | None = None
    if cues:
        srt_file = exports_dir / "final.srt"
        srt_file.write_text(
            export_srt(cues, include_speaker_prefix=bool(sub_style.get("include_speaker_prefix"))),
            encoding="utf-8",
        )
        (exports_dir / "final.ass").write_text(
            export_ass(cues, sub_style, play_res_x=out_w, play_res_y=out_h),
            encoding="utf-8",
        )

    res = assemble_final_video(
        resolved_scenes,
        str(out_file),
        music_path=music_file,
        music_volume=float(project.get("music_volume") if project.get("music_volume") is not None else 0.15),
        music_start_sec=float(project.get("music_start_sec") or 0.0),
        music_end_sec=project.get("music_end_sec"),
        music_fade_in_sec=float(project.get("music_fade_in_sec") if project.get("music_fade_in_sec") is not None else 0.5),
        music_fade_out_sec=float(project.get("music_fade_out_sec") if project.get("music_fade_out_sec") is not None else 1.5),
        music_loop=bool(project.get("music_loop", True)),
        music_ducking_enabled=bool(project.get("music_ducking_enabled", True)),
        music_duck_amount=float(project.get("music_duck_amount") if project.get("music_duck_amount") is not None else 0.65),
        export_resolution=res_str,
        export_fps=int(project.get("export_fps") or 24),
        export_crf=int(project.get("export_crf") or 23),
        export_audio_bitrate=str(project.get("export_audio_bitrate") or "128k"),
        subtitle_cues=cues,
        subtitle_mode=sub_mode,
        subtitle_style=sub_style,
        subtitle_srt_path=str(srt_file) if srt_file else None,
        progress_cb=progress_cb,
        on_process=on_process,
    )
    if res.get("assembled"):
        _write_project_credits_file(project_id, exports_dir)
        expected_dur = sum(float(s.get("duration_seconds") or 0) for s in raw_scenes) or None
        validation = validate_exported_video(
            out_file,
            cues=cues,
            expected_resolution=res_str,
            expected_duration=expected_dur,
            thorough=False,
        )
        save_export_validation(project_id, validation)
        res["validation"] = validation
        custom_dir = project.get("export_output_dir")
        if custom_dir:
            copied_to, copy_err = _copy_export_to_output_dir(out_file, str(custom_dir))
            if copied_to:
                res["copied_to"] = copied_to
            elif copy_err:
                res["copy_warning"] = copy_err
        rel = out_file.relative_to(REPO_ROOT).as_posix()
        update_project_final_video(project_id, rel)
        res["output_path"] = rel
    return res


def _execute_background_job(
    job: dict[str, Any],
    keys: dict[str, str],
    progress_cb: Any,
    is_cancelled_cb: Any,
    set_process_cb: Any,
) -> dict[str, Any]:
    project_id = str(job["project_id"])
    job_type = str(job["job_type"])
    payload = job.get("payload") or {}
    scene_filter = payload.get("scene_numbers")
    all_scenes = list_scenes(project_id)
    target_scenes = (
        [s for s in all_scenes if int(s["scene_number"]) in set(scene_filter)]
        if isinstance(scene_filter, list) and scene_filter
        else all_scenes
    )

    if job_type == "generate_keyframes_batch":
        replace_svg = bool(payload.get("replace_svg", False))
        todo = [
            s
            for s in target_scenes
            if not s.get("keyframe_path")
            or (replace_svg and str(s.get("keyframe_path")).lower().endswith(".svg"))
        ]
        total = max(1, len(todo))
        done = 0
        for scene in todo:
            if is_cancelled_cb():
                return {"generated": done, "cancelled": True}
            progress_cb(done, total, f"Generating keyframe for Scene {scene['scene_number']}")
            _worker_generate_keyframe(project_id, scene)
            done += 1
            progress_cb(done, total, f"Generated keyframe for Scene {scene['scene_number']}")
        return {"generated": done}

    if job_type == "generate_audio_batch":
        todo = [s for s in target_scenes if not s.get("audio_path")]
        total = max(1, len(todo))
        done = 0
        for scene in todo:
            if is_cancelled_cb():
                return {"generated": done, "cancelled": True}
            progress_cb(done, total, f"Generating audio for Scene {scene['scene_number']}")
            _worker_generate_audio(project_id, scene, elevenlabs_key=keys.get("elevenlabs"))
            done += 1
            progress_cb(done, total, f"Generated audio for Scene {scene['scene_number']}")
        return {"generated": done}

    if job_type == "render_scene":
        sn = payload.get("scene_number")
        scene = get_scene(project_id, int(sn)) if sn is not None else None
        if scene is None:
            raise ValueError(f"Scene {sn} not found.")
        progress_cb(0, 1, f"Rendering Scene {scene['scene_number']}")
        res = _worker_render_scene(
            project_id,
            scene,
            runway_key=keys.get("runway"),
            on_process=set_process_cb,
            confirm_paid=bool(payload.get("confirm_paid")),
            runway_model=payload.get("runway_model"),
        )
        if not res.get("rendered"):
            raise RuntimeError(str(res.get("message") or "Render failed."))
        progress_cb(1, 1, f"Rendered Scene {scene['scene_number']}")
        return res

    if job_type == "render_scenes_batch":
        todo = list(target_scenes)
        total = max(1, len(todo))
        rendered = 0
        errors: list[str] = []
        for idx, scene in enumerate(todo):
            if is_cancelled_cb():
                return {"rendered": rendered, "errors": errors, "cancelled": True}
            progress_cb(idx, total, f"Rendering Scene {scene['scene_number']}")
            res = _worker_render_scene(
                project_id,
                scene,
                runway_key=keys.get("runway"),
                on_process=set_process_cb,
                confirm_paid=bool(payload.get("confirm_paid")),
                runway_model=payload.get("runway_model"),
            )
            if res.get("rendered"):
                rendered += 1
            else:
                errors.append(f"Scene {scene['scene_number']}: {res.get('message')}")
            progress_cb(idx + 1, total, f"Processed Scene {scene['scene_number']}")
        if errors and rendered == 0:
            raise RuntimeError("; ".join(errors[:3]))
        return {"rendered": rendered, "errors": errors}

    if job_type == "export_video":
        progress_cb(0, 1, "Exporting final episode video")
        res = _worker_export_project(
            project_id,
            on_process=set_process_cb,
            progress_cb=progress_cb,
        )
        if not res.get("assembled"):
            raise RuntimeError(str(res.get("message") or "Export failed."))
        progress_cb(1, 1, "Export completed")
        return res

    if job_type == "render_episode":
        total_steps = max(1, len(all_scenes) * 3 + 1)
        step = 0
        for scene in all_scenes:
            if is_cancelled_cb():
                return {"cancelled": True, "step": step}
            sn = int(scene["scene_number"])
            if not scene.get("keyframe_path") or str(scene.get("keyframe_path")).lower().endswith(".svg"):
                progress_cb(step, total_steps, f"Keyframe for Scene {sn}")
                _worker_generate_keyframe(project_id, scene)
            step += 1
        for scene in list_scenes(project_id):
            if is_cancelled_cb():
                return {"cancelled": True, "step": step}
            sn = int(scene["scene_number"])
            if not scene.get("audio_path"):
                progress_cb(step, total_steps, f"Audio for Scene {sn}")
                _worker_generate_audio(project_id, scene, elevenlabs_key=keys.get("elevenlabs"))
            step += 1
        for scene in list_scenes(project_id):
            if is_cancelled_cb():
                return {"cancelled": True, "step": step}
            sn = int(scene["scene_number"])
            if not scene.get("clip_path") or scene.get("clip_stale"):
                progress_cb(step, total_steps, f"Rendering Scene {sn}")
                r = _worker_render_scene(
                    project_id,
                    scene,
                    runway_key=keys.get("runway"),
                    on_process=set_process_cb,
                    confirm_paid=bool(payload.get("confirm_paid")),
                    runway_model=payload.get("runway_model"),
                )
                if not r.get("rendered"):
                    raise RuntimeError(f"Scene {sn} render failed: {r.get('message')}")
            step += 1
        if is_cancelled_cb():
            return {"cancelled": True, "step": step}
        progress_cb(step, total_steps, "Assembling final episode MP4")
        export_res = _worker_export_project(project_id, on_process=set_process_cb)
        if not export_res.get("assembled"):
            raise RuntimeError(str(export_res.get("message") or "Episode export failed."))
        progress_cb(total_steps, total_steps, "Episode build completed")
        return export_res

    if job_type == "process_pdf":
        filename = str(payload.get("filename") or "").strip()
        safe_name = _validate_filename(filename)
        project_dir = _resolve_project_dir(project_id)
        pdf_path = (project_dir / safe_name).resolve()
        pages_dir = (project_dir / "pages" / pdf_path.stem).resolve()
        res = process_pdf_file(
            pdf_path,
            pages_dir,
            progress_cb=progress_cb,
            is_cancelled_cb=is_cancelled_cb,
        )
        if not res.get("processed"):
            if res.get("status") == "cancelled":
                return res
            raise RuntimeError(str(res.get("message") or "PDF processing failed."))
        saved_pages_input = []
        for p in res.get("pages") or []:
            raw_img = p.get("image_path")
            rel_img = None
            if raw_img:
                img_path = Path(str(raw_img)).resolve()
                if REPO_ROOT.resolve() in img_path.parents:
                    rel_img = img_path.relative_to(REPO_ROOT).as_posix()
            saved_pages_input.append(
                {
                    "page_number": p["page_number"],
                    "page_type": p["page_type"],
                    "extracted_text": p.get("extracted_text") or "",
                    "image_path": rel_img,
                }
            )
        replace_document_pages(project_id, safe_name, saved_pages_input)
        return {
            "status": res.get("status"),
            "total_pages": res.get("total_pages", 0),
            "scanned_pages": res.get("scanned_pages", 0),
            "rendered_pages": res.get("rendered_pages", 0),
            "message": res.get("message"),
        }

    raise ValueError(f"Unhandled job_type: {job_type}")


@app.post("/projects/{project_id}/jobs", status_code=202)
async def enqueue_project_job(
    project_id: str,
    payload: JobCreateRequest,
    x_elevenlabs_key: str | None = Header(default=None, alias="X-ElevenLabs-Key"),
    x_runway_key: str | None = Header(default=None, alias="X-Runway-Key"),
) -> Any:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if payload.job_type not in SUPPORTED_JOB_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported job_type. Allowed: {', '.join(SUPPORTED_JOB_TYPES)}.",
        )

    target_key = ""
    if payload.job_type == "render_scene":
        if payload.scene_number is None or payload.scene_number < 1:
            raise HTTPException(status_code=400, detail="scene_number >= 1 required for render_scene.")
        target_key = f"scene_{payload.scene_number}"
    elif payload.scene_numbers:
        target_key = "scenes_" + "_".join(str(n) for n in sorted(set(payload.scene_numbers)))

    job_payload = {
        "scene_number": payload.scene_number,
        "scene_numbers": payload.scene_numbers,
        "replace_svg": payload.replace_svg,
    }
    ephemeral_keys: dict[str, str] = {}
    if (x_elevenlabs_key or "").strip():
        ephemeral_keys["elevenlabs"] = x_elevenlabs_key.strip()  # type: ignore[union-attr]
    if (x_runway_key or "").strip():
        ephemeral_keys["runway"] = x_runway_key.strip()  # type: ignore[union-attr]

    try:
        job = job_manager.enqueue(
            project_id=project_id,
            job_type=payload.job_type,
            target_key=target_key,
            payload=job_payload,
            ephemeral_keys=ephemeral_keys,
        )
    except DuplicateJobError as exc:
        return JSONResponse(
            status_code=409,
            content={"detail": str(exc), "existing_job": exc.existing_job},
        )
    return job


@app.get("/projects/{project_id}/jobs")
async def get_project_jobs(project_id: str, status: str | None = None) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return list_jobs(project_id, status=status)


@app.get("/jobs/{job_id}")
async def get_single_job(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@app.post("/jobs/{job_id}/cancel")
async def cancel_single_job(job_id: str) -> dict[str, Any]:
    job = job_manager.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@app.post("/jobs/{job_id}/retry")
async def retry_single_job(
    job_id: str,
    x_elevenlabs_key: str | None = Header(default=None, alias="X-ElevenLabs-Key"),
    x_runway_key: str | None = Header(default=None, alias="X-Runway-Key"),
) -> Any:
    ephemeral_keys: dict[str, str] = {}
    if (x_elevenlabs_key or "").strip():
        ephemeral_keys["elevenlabs"] = x_elevenlabs_key.strip()  # type: ignore[union-attr]
    if (x_runway_key or "").strip():
        ephemeral_keys["runway"] = x_runway_key.strip()  # type: ignore[union-attr]
    try:
        job = job_manager.retry(job_id, ephemeral_keys=ephemeral_keys)
    except DuplicateJobError as exc:
        return JSONResponse(
            status_code=409,
            content={"detail": str(exc), "existing_job": exc.existing_job},
        )
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


# --- Task B6: Readiness Checklist & Zero-Dependency Local Preview ---


@app.get("/projects/{project_id}/readiness")
async def get_project_readiness(project_id: str) -> dict[str, Any]:
    _validate_project_id(project_id)
    return _compute_project_readiness(project_id)


@app.post("/projects/{project_id}/preview/open")
async def open_project_preview(
    project_id: str,
    payload: PreviewOpenRequest,
) -> dict[str, Any]:
    target = _validate_preview_path(project_id, payload.relative_path)
    if hasattr(os, "startfile"):
        try:
            os.startfile(str(target))  # type: ignore[attr-defined]
        except OSError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to open preview in default Windows player: {exc}",
            ) from exc
        return {
            "opened": True,
            "path": target.relative_to(REPO_ROOT).as_posix(),
            "message": f"Opened {target.name} in default Windows player.",
        }
    return {
        "opened": False,
        "path": target.relative_to(REPO_ROOT).as_posix(),
        "message": "os.startfile is unavailable on this platform.",
    }


# ===========================================================================
# Milestone C — Documents, PDF, Local OCR, Story Analysis, Multi-Ref, Review
# ===========================================================================


class PageOcrRequest(BaseModel):
    reading_order: str = "ltr"
    prefer_gemini: bool = False


class PageUpdateRequest(BaseModel):
    extracted_text: str | None = None
    ocr_regions: list[dict[str, Any]] | None = None
    reading_order: str | None = None


class AnalyzeStoryRequest(BaseModel):
    filename: str | None = None
    text: str | None = None


class SceneSplitRequest(BaseModel):
    split_at_line: int | None = None


class SceneMergeRequest(BaseModel):
    first_scene_number: int = Field(..., ge=1)


class ReviewStatusRequest(BaseModel):
    status: str = Field(..., min_length=1)


VALID_REVIEW_STATUSES = {"draft", "approved", "rejected"}
VALID_READING_ORDERS = {"ltr", "rtl_vertical"}


@app.get("/system/ocr")
async def system_ocr_status() -> dict[str, Any]:
    ocr_info = check_local_ocr_available()
    pdf_info = check_pdf_capabilities()
    return {**ocr_info, **pdf_info}


@app.post("/projects/{project_id}/documents/{filename}/process", status_code=202)
async def process_project_document(project_id: str, filename: str) -> Any:
    project_dir = _resolve_project_dir(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    safe_name = _validate_filename(filename)
    doc_path = (project_dir / safe_name).resolve()
    if project_dir not in doc_path.parents or not doc_path.is_file():
        raise HTTPException(status_code=404, detail=f"Document '{safe_name}' not found.")
    ext = doc_path.suffix.lower()
    if ext == ".pdf":
        try:
            return job_manager.enqueue(
                project_id=project_id,
                job_type="process_pdf",
                target_key=f"pdf_{safe_name}",
                payload={"filename": safe_name},
            )
        except DuplicateJobError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": str(exc), "existing_job": exc.existing_job},
            )
    if ext in STORY_EXTENSIONS:
        try:
            text = await asyncio.to_thread(extract_document_text, doc_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        pages = replace_document_pages(
            project_id,
            safe_name,
            [{"page_number": 1, "page_type": "text", "extracted_text": text, "image_path": None}],
        )
        return JSONResponse(
            status_code=200,
            content={"status": "processed", "filename": safe_name, "pages": pages},
        )
    if ext in KEYFRAME_IMAGE_EXTENSIONS:
        rel = doc_path.relative_to(REPO_ROOT).as_posix()
        pages = replace_document_pages(
            project_id,
            safe_name,
            [{"page_number": 1, "page_type": "image", "extracted_text": "", "image_path": rel}],
        )
        return JSONResponse(
            status_code=200,
            content={"status": "processed", "filename": safe_name, "pages": pages},
        )
    raise HTTPException(status_code=400, detail=f"Cannot process document type '{ext}'.")


@app.get("/projects/{project_id}/pages")
async def get_project_pages(
    project_id: str,
    filename: str | None = None,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return list_document_pages(project_id, source_filename=filename)


@app.post("/projects/{project_id}/pages/{page_id}/ocr")
async def run_page_ocr(
    project_id: str,
    page_id: int,
    payload: PageOcrRequest = Body(default=PageOcrRequest()),
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id) or {}
    page = get_document_page(project_id, page_id)
    if page is None:
        raise HTTPException(status_code=404, detail=f"Page {page_id} not found.")
    order = payload.reading_order.strip().lower()
    if order not in VALID_READING_ORDERS:
        raise HTTPException(status_code=400, detail="reading_order must be 'ltr' or 'rtl_vertical'.")
    raw_img = page.get("image_path")
    if not raw_img:
        raise HTTPException(status_code=400, detail="Page has no image file to run OCR on.")
    img_path = (REPO_ROOT.resolve() / str(raw_img)).resolve()
    if project_dir not in img_path.parents or not img_path.is_file():
        raise HTTPException(status_code=404, detail="Page image not found on disk.")
    img_bytes = img_path.read_bytes()
    mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
    offline = bool(project.get("offline_mode")) or (
        isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
    )
    clean_gemini = "" if offline else (x_gemini_key or "").strip()

    if payload.prefer_gemini and clean_gemini:
        provider = GeminiVisionOCRProvider(
            gemini_key=clean_gemini,
            mime_type=mime,
            known_characters=[c["name"] for c in list_characters(project_id) if c.get("name")],
        )
    elif check_local_ocr_available()["local_ocr_available"]:
        provider = RapidOCRProvider()
    elif clean_gemini:
        provider = GeminiVisionOCRProvider(
            gemini_key=clean_gemini,
            mime_type=mime,
            known_characters=[c["name"] for c in list_characters(project_id) if c.get("name")],
        )
    else:
        provider = ManualFallbackProvider()

    try:
        ocr_res = await asyncio.to_thread(provider.extract_regions, img_bytes, order)
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=redact_secrets(str(exc), [x_gemini_key]),
        ) from exc

    updated = update_document_page(
        project_id,
        page_id,
        extracted_text=ocr_res["full_text"] or page.get("extracted_text") or "",
        ocr_regions=ocr_res["regions"],
        ocr_provider=ocr_res["provider"],
        reading_order=order,
    )
    return {"ocr": ocr_res, "page": updated}


@app.patch("/projects/{project_id}/pages/{page_id}")
async def patch_project_page(
    project_id: str,
    page_id: int,
    payload: PageUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if payload.reading_order is not None and payload.reading_order not in VALID_READING_ORDERS:
        raise HTTPException(status_code=400, detail="reading_order must be 'ltr' or 'rtl_vertical'.")
    updated = update_document_page(
        project_id,
        page_id,
        extracted_text=payload.extracted_text,
        ocr_regions=payload.ocr_regions,
        reading_order=payload.reading_order,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Page {page_id} not found.")
    return updated


@app.post("/projects/{project_id}/pages/{page_id}/to-scene", status_code=201)
async def convert_page_to_scene(project_id: str, page_id: int) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    page = get_document_page(project_id, page_id)
    if page is None:
        raise HTTPException(status_code=404, detail=f"Page {page_id} not found.")
    existing = list_scenes(project_id)
    next_num = max((int(s.get("scene_number") or 0) for s in existing), default=0) + 1

    copied_kf_rel: str | None = None
    raw_img = page.get("image_path")
    if raw_img:
        src = (REPO_ROOT.resolve() / str(raw_img)).resolve()
        if project_dir in src.parents and src.is_file():
            kf_dir = (project_dir / "keyframes").resolve()
            kf_dir.mkdir(parents=True, exist_ok=True)
            dst = (kf_dir / f"scene_{next_num}{src.suffix}").resolve()
            shutil.copy2(src, dst)
            copied_kf_rel = dst.relative_to(REPO_ROOT).as_posix()

    text = str(page.get("extracted_text") or "").strip()
    words = len(text.split())
    duration = max(3, min(30, int((words / 2.5) + 0.999) if words else 5))
    return append_scene(
        project_id,
        {
            "scene_number": next_num,
            "title": f"{page['source_filename']} p.{page['page_number']}",
            "narration": text,
            "visual_prompt": f"anime style, page {page['page_number']} from {page['source_filename']}",
            "camera_angle": "medium shot",
            "duration_seconds": duration,
            "keyframe_path": copied_kf_rel,
        },
    )


@app.post("/projects/{project_id}/analyze-story")
async def run_story_analysis(
    project_id: str,
    payload: AnalyzeStoryRequest = Body(default=AnalyzeStoryRequest()),
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
    x_groq_key: str | None = Header(default=None, alias="X-Groq-Key"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

    source_filename = payload.filename
    text = (payload.text or "").strip()
    if not text:
        if source_filename:
            safe_name = _validate_filename(source_filename)
            target = (project_dir / safe_name).resolve()
            if project_dir not in target.parents or not target.is_file():
                raise HTTPException(status_code=404, detail=f"File '{safe_name}' not found.")
            try:
                text = await asyncio.to_thread(extract_document_text, target)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            source_filename = safe_name
        else:
            candidates = [
                p for p in project_dir.iterdir()
                if p.is_file() and p.suffix.lower() in STORY_EXTENSIONS
            ] if project_dir.exists() else []
            if candidates:
                target = max(candidates, key=lambda p: p.stat().st_mtime)
                text = await asyncio.to_thread(extract_document_text, target)
                source_filename = target.name
            else:
                text = "\n\n".join(s.get("narration") or "" for s in list_scenes(project_id)).strip()
    if not text:
        raise HTTPException(status_code=400, detail="No story text available to analyze.")

    offline = bool(project.get("offline_mode")) or (
        isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
    )
    eff_gemini = None if offline else x_gemini_key
    eff_groq = None if offline else x_groq_key

    try:
        analysis, provider_used = await asyncio.to_thread(
            analyze_story,
            text,
            gemini_key=eff_gemini,
            groq_key=eff_groq,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=redact_secrets(str(exc), [x_gemini_key, x_groq_key]),
        ) from exc

    if provider_used in {"gemini", "groq"}:
        log_provider_usage(
            project_id=project_id,
            provider=provider_used,
            domain="llm",
            model=provider_used,
            duration_seconds=0.0,
            estimated_cost_usd=0.0,
            status="succeeded",
        )

    return save_story_analysis(project_id, source_filename, provider_used, analysis)


@app.get("/projects/{project_id}/story-analysis")
async def fetch_story_analysis(project_id: str) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    latest = get_latest_story_analysis(project_id)
    if latest is None:
        raise HTTPException(status_code=404, detail="No story analysis found for this project.")
    return latest


@app.post("/projects/{project_id}/characters/import-from-analysis")
async def import_characters_from_analysis(project_id: str) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    latest = get_latest_story_analysis(project_id)
    if latest is None:
        raise HTTPException(status_code=404, detail="Run story analysis first.")
    existing_names = {str(c["name"]).strip().lower() for c in list_characters(project_id)}
    detected = (latest.get("analysis") or {}).get("characters") or []
    added: list[dict[str, Any]] = []
    skipped = 0
    for entry in detected:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name or name.lower() in existing_names:
            skipped += 1
            continue
        existing_names.add(name.lower())
        char = add_character(
            project_id=project_id,
            name=name,
            description=str(entry.get("description") or entry.get("appearance") or "").strip(),
            personality=_clean_optional_text(entry.get("personality")),
        )
        added.append(char)
    return {"added": added, "skipped": skipped}


# --- Task C5: Character Multi-References ---


@app.get("/projects/{project_id}/characters/{character_id}/references")
async def get_character_references(project_id: str, character_id: int) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    return list_character_references(project_id, character_id)


@app.post("/projects/{project_id}/characters/{character_id}/references", status_code=201)
async def upload_character_extra_reference(
    project_id: str,
    character_id: int,
    file: UploadFile = File(...),
    label: str | None = Form(default=None),
    category: str = Form(default="custom"),
    description: str | None = Form(default=None),
    is_primary: bool = Form(default=False),
    outfit_id: str | None = Form(default=None),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        if get_character(project_id, character_id) is None:
            raise HTTPException(status_code=404, detail="Character not found.")
        clean_category = (category.strip().lower() if isinstance(category, str) else "custom") or "custom"
        clean_is_primary = bool(is_primary) if isinstance(is_primary, bool) else False
        clean_outfit_id: int | None = None
        if isinstance(outfit_id, str) and outfit_id.strip():
            try:
                clean_outfit_id = int(outfit_id.strip())
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="outfit_id must be an integer.") from exc
            if get_character_outfit(project_id, character_id, clean_outfit_id) is None:
                raise HTTPException(
                    status_code=400,
                    detail="outfit_id does not belong to this character and project.",
                )
        if clean_category not in VALID_REFERENCE_CATEGORIES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid category '{clean_category}'. Allowed: {', '.join(VALID_REFERENCE_CATEGORIES)}.",
            )
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded reference image must have a filename.")
        ext = Path(file.filename).suffix.lower()
        if ext not in KEYFRAME_IMAGE_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .png, .jpg, and .jpeg images are allowed.")
        data = await _read_upload_with_limit(file, MAX_REFERENCE_IMAGE_BYTES)
        ok, reason = validate_image_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        chars_dir = (project_dir / "characters").resolve()
        chars_dir.mkdir(parents=True, exist_ok=True)
        unique_name = f"char_{character_id}_{uuid.uuid4().hex[:8]}{ext}"
        out_file = (chars_dir / unique_name).resolve()
        _atomic_write_bytes(out_file, data, prefix=".cref_")
        w, h = await asyncio.to_thread(probe_image_dimensions, out_file)
        mime = "image/png" if ext == ".png" else "image/jpeg"
        rel = out_file.relative_to(REPO_ROOT).as_posix()
        return add_character_reference(
            project_id,
            character_id,
            rel,
            label=_clean_optional_text(label),
            category=clean_category,
            description=_clean_optional_text(description),
            is_primary=clean_is_primary,
            mime_type=mime,
            width=w,
            height=h,
            size_bytes=len(data),
            outfit_id=clean_outfit_id,
        )
    finally:
        await file.close()


@app.patch("/projects/{project_id}/characters/{character_id}/references/{ref_id}")
async def edit_character_extra_reference(
    project_id: str,
    character_id: int,
    ref_id: int,
    payload: CharacterReferenceUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    raw_updates = payload.model_dump(exclude_unset=True)
    cleaned: dict[str, Any] = {}
    for key, value in raw_updates.items():
        if key == "category":
            cat = (str(value).strip().lower() if value else "custom")
            if cat not in VALID_REFERENCE_CATEGORIES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid category '{cat}'. Allowed: {', '.join(VALID_REFERENCE_CATEGORIES)}.",
                )
            cleaned["category"] = cat
        elif key == "is_primary":
            if value is not None:
                cleaned["is_primary"] = bool(value)
        elif key == "outfit_id":
            if value is None:
                cleaned["outfit_id"] = None
            else:
                oid = int(value)
                if get_character_outfit(project_id, character_id, oid) is None:
                    raise HTTPException(
                        status_code=400,
                        detail="outfit_id does not belong to this character and project.",
                    )
                cleaned["outfit_id"] = oid
        else:
            cleaned[key] = _clean_optional_text(value)
    updated = update_character_reference(project_id, character_id, ref_id, **cleaned)
    if updated is None:
        raise HTTPException(status_code=404, detail="Reference image not found.")
    return updated


@app.post("/projects/{project_id}/characters/{character_id}/references/{ref_id}/replace")
async def replace_character_extra_reference(
    project_id: str,
    character_id: int,
    ref_id: int,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        existing = db_get_character_reference(project_id, character_id, ref_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Reference image not found.")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded reference image must have a filename.")
        ext = Path(file.filename).suffix.lower()
        if ext not in KEYFRAME_IMAGE_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .png, .jpg, and .jpeg images are allowed.")
        data = await _read_upload_with_limit(file, MAX_REFERENCE_IMAGE_BYTES)
        ok, reason = validate_image_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        chars_dir = (project_dir / "characters").resolve()
        chars_dir.mkdir(parents=True, exist_ok=True)
        unique_name = f"char_{character_id}_{uuid.uuid4().hex[:8]}{ext}"
        out_file = (chars_dir / unique_name).resolve()
        _atomic_write_bytes(out_file, data, prefix=".cref_")
        w, h = await asyncio.to_thread(probe_image_dimensions, out_file)
        mime = "image/png" if ext == ".png" else "image/jpeg"
        rel = out_file.relative_to(REPO_ROOT).as_posix()
        updated = update_character_reference(
            project_id,
            character_id,
            ref_id,
            image_path=rel,
            mime_type=mime,
            width=w,
            height=h,
            size_bytes=len(data),
        )
        old_raw = existing.get("image_path")
        if old_raw and old_raw != rel:
            old_file = (REPO_ROOT.resolve() / str(old_raw)).resolve()
            if chars_dir in old_file.parents and old_file.is_file():
                try:
                    old_file.unlink()
                    _remove_reference_thumb(chars_dir, old_file.name)
                except OSError as exc:
                    logger.warning("Failed removing replaced reference %s: %s", old_raw, exc)
        if updated is None:
            raise HTTPException(status_code=404, detail="Reference image not found.")
        return updated
    finally:
        await file.close()


@app.post("/projects/{project_id}/characters/{character_id}/references/reorder")
async def reorder_character_extra_references(
    project_id: str,
    character_id: int,
    payload: CharacterReferenceReorderRequest,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    existing = list_character_references(project_id, character_id)
    existing_ids = [int(r["id"]) for r in existing]
    if sorted(payload.ref_ids) != sorted(existing_ids):
        raise HTTPException(
            status_code=400,
            detail="ref_ids must be an exact permutation of this character's reference images.",
        )
    return reorder_character_references(project_id, character_id, payload.ref_ids)


# --- Stage 2: Character Outfits ---


@app.get("/projects/{project_id}/characters/{character_id}/outfits")
async def get_character_outfits(project_id: str, character_id: int) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    return list_character_outfits(project_id, character_id)


@app.post("/projects/{project_id}/characters/{character_id}/outfits", status_code=201)
async def create_character_outfit(
    project_id: str,
    character_id: int,
    payload: CharacterOutfitCreateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Outfit name must not be empty.")
    return add_character_outfit(
        project_id,
        character_id,
        name=name,
        description=_clean_optional_text(payload.description),
        is_default=bool(payload.is_default),
    )


@app.patch("/projects/{project_id}/characters/{character_id}/outfits/{outfit_id}")
async def edit_character_outfit(
    project_id: str,
    character_id: int,
    outfit_id: int,
    payload: CharacterOutfitUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    raw_updates = payload.model_dump(exclude_unset=True)
    cleaned: dict[str, Any] = {}
    for key, value in raw_updates.items():
        if key == "name":
            if value is None or not str(value).strip():
                raise HTTPException(status_code=400, detail="Outfit name must not be empty.")
            cleaned["name"] = str(value).strip()
        elif key == "is_default":
            if value is not None:
                cleaned["is_default"] = bool(value)
        else:
            cleaned[key] = _clean_optional_text(value)
    updated = update_character_outfit(project_id, character_id, outfit_id, **cleaned)
    if updated is None:
        raise HTTPException(status_code=404, detail="Outfit not found.")
    return updated


@app.delete("/projects/{project_id}/characters/{character_id}/outfits/{outfit_id}")
async def remove_character_outfit(
    project_id: str,
    character_id: int,
    outfit_id: int,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_character(project_id, character_id) is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    deleted = delete_character_outfit(project_id, character_id, outfit_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Outfit not found.")
    return {"deleted": True, "outfit_id": outfit_id}


# --- Stage 3: Scene Character Assignments & Reference Bundle ---


def _collect_scene_memory_maps(
    project_id: str,
) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]], dict[int, list[dict[str, Any]]], dict[int, dict[str, Any]]]:
    chars = list_characters(project_id)
    chars_by_id = {int(c["id"]): c for c in chars}
    outfits_by_id: dict[int, dict[str, Any]] = {}
    default_outfits_by_char: dict[int, dict[str, Any]] = {}
    refs_by_char: dict[int, list[dict[str, Any]]] = {}
    for c in chars:
        cid = int(c["id"])
        c_outfits = list_character_outfits(project_id, cid)
        for o in c_outfits:
            outfits_by_id[int(o["id"])] = o
            if o.get("is_default"):
                default_outfits_by_char[cid] = o
        refs_by_char[cid] = list_character_references(project_id, cid)
    return chars_by_id, outfits_by_id, refs_by_char, default_outfits_by_char


def _enrich_scene_assignments(project_id: str, scene_id: int) -> list[dict[str, Any]]:
    assignments = list_scene_character_assignments(project_id, scene_id)
    chars_by_id, outfits_by_id, refs_by_char, default_outfits = _collect_scene_memory_maps(project_id)
    enriched: list[dict[str, Any]] = []
    for a in assignments:
        cid = int(a["character_id"])
        char = chars_by_id.get(cid)
        if char is None:
            continue
        oid = a.get("outfit_id")
        outfit = outfits_by_id.get(int(oid)) if oid is not None else default_outfits.get(cid)
        item = dict(a)
        item["character_name"] = char.get("name")
        item["consistency_mode"] = a.get("consistency_override") or char.get("consistency_mode") or "locked"
        item["resolved_outfit_id"] = int(outfit["id"]) if outfit else None
        item["resolved_outfit_name"] = outfit.get("name") if outfit else None
        item["resolved_outfit_description"] = (
            outfit.get("description") if outfit else char.get("outfit")
        )
        item["reference_count"] = len(refs_by_char.get(cid) or [])
        enriched.append(item)
    return enriched


@app.get("/projects/{project_id}/scenes/{scene_id}/characters")
async def get_scene_character_assignments(project_id: str, scene_id: int) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_scene_by_id(project_id, scene_id) is None:
        raise HTTPException(status_code=404, detail=f"Scene id={scene_id} not found.")
    return _enrich_scene_assignments(project_id, scene_id)


@app.post("/projects/{project_id}/scenes/{scene_id}/characters")
async def assign_character_to_scene(
    project_id: str,
    scene_id: int,
    payload: SceneCharacterAssignRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_scene_by_id(project_id, scene_id) is None:
        raise HTTPException(status_code=404, detail=f"Scene id={scene_id} not found.")
    if get_character(project_id, int(payload.character_id)) is None:
        raise HTTPException(status_code=400, detail="character_id does not belong to this project.")
    if payload.outfit_id is not None:
        if get_character_outfit(project_id, int(payload.character_id), int(payload.outfit_id)) is None:
            raise HTTPException(
                status_code=400,
                detail="outfit_id does not belong to this character and project.",
            )
    override_mode = _clean_optional_text(payload.consistency_override)
    if override_mode is not None:
        override_mode = override_mode.lower()
        if override_mode not in VALID_CONSISTENCY_MODES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid consistency_override '{override_mode}'. Allowed: {', '.join(VALID_CONSISTENCY_MODES)}.",
            )
    upsert_scene_character_assignment(
        project_id,
        scene_id,
        int(payload.character_id),
        outfit_id=int(payload.outfit_id) if payload.outfit_id is not None else None,
        consistency_override=override_mode,
        appearance_override=_clean_optional_text(payload.appearance_override),
    )
    enriched = _enrich_scene_assignments(project_id, scene_id)
    for item in enriched:
        if int(item["character_id"]) == int(payload.character_id):
            return item
    raise HTTPException(status_code=500, detail="Failed loading saved assignment.")


@app.get("/projects/{project_id}/scenes/{scene_id}/characters/suggest")
async def suggest_scene_characters(project_id: str, scene_id: int) -> dict[str, Any]:
    _validate_project_id(project_id)
    scene = get_scene_by_id(project_id, scene_id)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene id={scene_id} not found.")
    chars = list_characters(project_id)
    assigned = {
        int(a["character_id"])
        for a in list_scene_character_assignments(project_id, scene_id)
    }
    return {
        "scene_id": scene_id,
        "suggestions": suggest_characters_in_scene_text(scene, chars, assigned),
    }


@app.patch("/projects/{project_id}/scenes/{scene_id}/characters/{assignment_id}")
async def edit_scene_character_assignment(
    project_id: str,
    scene_id: int,
    assignment_id: int,
    payload: SceneCharacterUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    existing = get_scene_character_assignment(project_id, scene_id, assignment_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Scene character assignment not found.")
    raw_updates = payload.model_dump(exclude_unset=True)
    cleaned: dict[str, Any] = {}
    cid = int(existing["character_id"])
    for key, value in raw_updates.items():
        if key == "outfit_id":
            if value is None:
                cleaned["outfit_id"] = None
            else:
                oid = int(value)
                if get_character_outfit(project_id, cid, oid) is None:
                    raise HTTPException(
                        status_code=400,
                        detail="outfit_id does not belong to this character and project.",
                    )
                cleaned["outfit_id"] = oid
        elif key == "consistency_override":
            if value is None or not str(value).strip():
                cleaned["consistency_override"] = None
            else:
                mode = str(value).strip().lower()
                if mode not in VALID_CONSISTENCY_MODES:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invalid consistency_override '{mode}'. Allowed: {', '.join(VALID_CONSISTENCY_MODES)}.",
                    )
                cleaned["consistency_override"] = mode
        elif key == "sort_order":
            if value is not None:
                cleaned["sort_order"] = int(value)
        else:
            cleaned[key] = _clean_optional_text(value)
    updated = update_scene_character_assignment(project_id, scene_id, assignment_id, **cleaned)
    if updated is None:
        raise HTTPException(status_code=404, detail="Scene character assignment not found.")
    for item in _enrich_scene_assignments(project_id, scene_id):
        if int(item["id"]) == assignment_id:
            return item
    return updated


@app.delete("/projects/{project_id}/scenes/{scene_id}/characters/{assignment_id}")
async def remove_scene_character_assignment(
    project_id: str,
    scene_id: int,
    assignment_id: int,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    deleted = delete_scene_character_assignment(project_id, scene_id, assignment_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Scene character assignment not found.")
    return {"deleted": True, "assignment_id": assignment_id}


@app.get("/projects/{project_id}/scenes/{scene_id}/reference-bundle")
async def get_scene_reference_bundle(project_id: str, scene_id: int) -> dict[str, Any]:
    _validate_project_id(project_id)
    scene = get_scene_by_id(project_id, scene_id)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene id={scene_id} not found.")
    assignments = list_scene_character_assignments(project_id, scene_id)
    chars_by_id, outfits_by_id, refs_by_char, default_outfits = _collect_scene_memory_maps(project_id)
    return build_scene_reference_bundle(
        scene,
        assignments,
        chars_by_id,
        outfits_by_id,
        refs_by_char,
        default_outfits_by_char_id=default_outfits,
    )


@app.post("/projects/{project_id}/scenes/{scene_id}/video/prepare")
async def prepare_scene_video_request(
    project_id: str,
    scene_id: int,
    payload: VideoPrepareRequest = Body(default=VideoPrepareRequest()),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    """Dry-run ($0.00) builder validating a reference-guided VideoGenerationRequest."""
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    scene = get_scene_by_id(project_id, scene_id)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene id={scene_id} not found.")

    pid = (payload.provider_id or "ffmpeg").strip().lower()
    if pid == "mock_video":
        pid = "mock"
    if pid not in VIDEO_PROVIDER_CAPABILITIES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown video provider '{pid}'. Allowed: {', '.join(VIDEO_PROVIDER_CAPABILITIES.keys())}.",
        )

    caps = dict(VIDEO_PROVIDER_CAPABILITIES[pid])
    mode = (payload.generation_mode or "image_to_video").strip().lower()
    aspect_ratio = str(project.get("aspect_ratio") or "16:9")
    duration = float(payload.duration_seconds or scene.get("duration_seconds") or 5.0)
    duration = max(1.0, min(60.0, duration))

    assignments = list_scene_character_assignments(project_id, scene_id) if payload.use_character_memory else []
    chars_by_id, outfits_by_id, refs_by_char, default_outfits = _collect_scene_memory_maps(project_id)
    bundle = build_scene_reference_bundle(
        scene,
        assignments,
        chars_by_id,
        outfits_by_id,
        refs_by_char,
        default_outfits_by_char_id=default_outfits,
    )

    ref_paths = [str(r["image_path"]) for r in bundle["reference_images"] if r.get("image_path")]
    char_context = "\n".join(c["prompt_block"] for c in bundle["characters"] if c.get("prompt_block"))
    keyframe_path = str(scene.get("keyframe_path") or "")

    compiled_prompt = bundle["prompt_text"] or str(scene.get("visual_prompt") or scene.get("title") or "")
    raw_override = payload.prompt_override.strip() if isinstance(payload.prompt_override, str) else ""
    effective_prompt = raw_override if raw_override else compiled_prompt

    req = VideoGenerationRequest(
        keyframe_path=keyframe_path,
        prompt_text=effective_prompt,
        output_path=f"storage/projects/{project_id}/clips/scene_{scene['scene_number']}.mp4",
        duration_seconds=duration,
        aspect_ratio=aspect_ratio,
        generation_mode=mode,
        reference_image_paths=ref_paths,
        character_context=char_context,
        negative_prompt=(payload.negative_prompt or "").strip(),
    )

    validation = validate_video_generation_request(
        caps,
        req,
        provider_id=pid,
        character_count=len(bundle["characters"]),
    )

    is_paid = pid in {"runway", "veo"}
    production_mode = str(project.get("production_mode") or "free_local").lower()
    offline = bool(project.get("offline_mode")) or (
        isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
    )
    selected_model: str | None = None
    if pid == "runway":
        try:
            selected_model = _resolve_runway_model(payload.model)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        billable_dur = 10 if int(duration) >= 8 else 5
        rate = RUNWAY_MODEL_EST_USD_PER_SEC.get(selected_model, RUNWAY_EST_USD_PER_SEC)
        estimated_usd = round(billable_dur * rate, 2)
    elif pid == "veo":
        resolved_veo_model, _needs_cfg, veo_warn = resolve_veo_model(payload.model)
        selected_model = resolved_veo_model
        if veo_warn and veo_warn not in validation["warnings"]:
            validation["warnings"].append(veo_warn)
        if ref_paths:
            billable_dur = VEO_FORCED_REF_DURATION
        else:
            raw_dur = int(round(duration))
            billable_dur = min(VEO_SUPPORTED_DURATIONS, key=lambda d: abs(d - raw_dur))
        estimated_usd = round(billable_dur * VEO_EST_USD_PER_SEC, 2)
    else:
        estimated_usd = 0.0

    budget_limit = project.get("budget_limit_usd")
    spent = float(get_provider_usage_summary(project_id).get("total_estimated_usd") or 0.0)
    would_exceed_budget = (
        is_paid
        and budget_limit is not None
        and (spent + estimated_usd > float(budget_limit))
    )

    return {
        "scene_id": scene_id,
        "scene_number": scene.get("scene_number"),
        "provider_id": pid,
        "model": selected_model,
        "compiled_prompt": compiled_prompt,
        "prompt_override_used": bool(raw_override),
        "capabilities": caps,
        "request_preview": {
            "generation_mode": req.generation_mode,
            "keyframe_path": req.keyframe_path or None,
            "prompt_text": req.prompt_text,
            "character_context": req.character_context,
            "reference_image_paths": req.reference_image_paths,
            "negative_prompt": req.negative_prompt,
            "duration_seconds": req.duration_seconds,
            "aspect_ratio": req.aspect_ratio,
            "output_path": req.output_path,
        },
        "reference_bundle_summary": {
            "character_count": len(bundle["characters"]),
            "reference_count": len(ref_paths),
            "warnings": bundle["warnings"],
        },
        "validation": validation,
        "estimated_cost_usd": estimated_usd,
        "requires_paid_approval": is_paid,
        "offline_mode": offline,
        "blocked_by_offline": is_paid and offline,
        "blocked_by_production_mode": is_paid and production_mode != "premium",
        "would_exceed_budget": would_exceed_budget,
    }


@app.delete("/projects/{project_id}/characters/{character_id}/references/{ref_id}")
async def remove_character_extra_reference(
    project_id: str,
    character_id: int,
    ref_id: int,
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    deleted = delete_character_reference(project_id, character_id, ref_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Reference image not found.")
    raw = deleted.get("image_path")
    if raw:
        cand = (REPO_ROOT.resolve() / str(raw)).resolve()
        if project_dir in cand.parents and cand.is_file():
            try:
                cand.unlink()
                _remove_reference_thumb((project_dir / "characters").resolve(), cand.name)
            except OSError as exc:
                logger.warning("Failed deleting character reference %s: %s", raw, exc)
    return {"deleted": True, "ref_id": ref_id}


# --- Task C6: Scene Split / Merge / Review / Regenerate ---


@app.post("/projects/{project_id}/scenes/{scene_number}/split")
async def split_single_scene(
    project_id: str,
    scene_number: int,
    payload: SceneSplitRequest = Body(default=SceneSplitRequest()),
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    orig = get_scene(project_id, scene_number)
    if orig is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    lines = [ln for ln in str(orig.get("narration") or "").splitlines() if ln.strip()]
    if len(lines) >= 2:
        idx = payload.split_at_line if (payload.split_at_line and 1 <= payload.split_at_line < len(lines)) else len(lines) // 2
        part_a = "\n".join(lines[:idx]).strip()
        part_b = "\n".join(lines[idx:]).strip()
    else:
        words = str(orig.get("narration") or "").split()
        if len(words) < 2:
            raise HTTPException(status_code=400, detail="Scene narration is too short to split.")
        mid = len(words) // 2
        part_a = " ".join(words[:mid])
        part_b = " ".join(words[mid:])

    updated = split_scene_row(
        project_id,
        scene_number,
        part_a_narration=part_a,
        part_b_narration=part_b,
        part_b_title=f"{orig['title']} (Part 2)",
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    return updated


@app.post("/projects/{project_id}/scenes/merge")
async def merge_two_scenes(
    project_id: str,
    payload: SceneMergeRequest,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    updated = merge_adjacent_scenes(project_id, payload.first_scene_number)
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Adjacent scenes {payload.first_scene_number} and {payload.first_scene_number + 1} not found.",
        )
    return updated


@app.post("/projects/{project_id}/scenes/{scene_number}/review")
async def review_scene(
    project_id: str,
    scene_number: int,
    payload: ReviewStatusRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    status = payload.status.strip().lower()
    if status not in VALID_REVIEW_STATUSES:
        raise HTTPException(status_code=400, detail="status must be draft, approved, or rejected.")
    updated = set_scene_review_status(project_id, scene_number, status)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    return updated


@app.post("/projects/{project_id}/scenes/{scene_number}/regenerate")
async def regenerate_scene_description(
    project_id: str,
    scene_number: int,
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
    x_groq_key: str | None = Header(default=None, alias="X-Groq-Key"),
) -> dict[str, Any]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    scene = get_scene(project_id, scene_number)
    if scene is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    narration = str(scene.get("narration") or scene.get("title") or "")
    try:
        regenerated, provider_used = await asyncio.to_thread(
            split_story_with_ai,
            narration,
            style=project.get("style") or "anime",
            gemini_key=x_gemini_key,
            groq_key=x_groq_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not regenerated:
        return {"provider_used": provider_used, "scene": scene}
    first = regenerated[0]
    updated = update_scene(
        project_id,
        scene_number,
        title=first.get("title") or scene["title"],
        visual_prompt=first.get("visual_prompt") or scene["visual_prompt"],
        camera_angle=first.get("camera_angle") or scene["camera_angle"],
    )
    return {"provider_used": provider_used, "scene": updated or scene}


@app.post("/projects/{project_id}/shots/{shot_id}/review")
async def review_shot(
    project_id: str,
    shot_id: int,
    payload: ReviewStatusRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    status = payload.status.strip().lower()
    if status not in VALID_REVIEW_STATUSES:
        raise HTTPException(status_code=400, detail="status must be draft, approved, or rejected.")
    updated = set_shot_review_status(project_id, shot_id, status)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found.")
    return updated


# ===========================================================================
# Milestone D — Image Assets, Providers, Production Modes & Cost Guard
# ===========================================================================

VALID_PRODUCTION_MODES = {"free_local", "free_experimental", "premium"}
VALID_ASPECT_RATIOS = set(ASPECT_RATIO_DIMENSIONS.keys())


class ProjectSettingsRequest(BaseModel):
    production_mode: str | None = None
    aspect_ratio: str | None = None
    offline_mode: bool | None = None
    budget_limit_usd: float | None = Field(default=None, ge=0.0)
    budget_warn_usd: float | None = Field(default=None, ge=0.0)


class AssetAssignRequest(BaseModel):
    target: str = Field(..., min_length=1)  # "scene" | "shot"
    scene_number: int | None = None
    shot_id: int | None = None


def _archive_image_asset(
    project_id: str,
    src_file: Path,
    *,
    source_type: str = "imported",
    original_filename: str | None = None,
    label: str | None = None,
    character_id: int | None = None,
) -> dict[str, Any] | None:
    """Archive a copy of an image into storage/projects/{project_id}/assets/ for reuse/history."""
    try:
        project_dir = _resolve_project_dir(project_id)
        assets_dir = (project_dir / "assets").resolve()
        assets_dir.mkdir(parents=True, exist_ok=True)
        ext = src_file.suffix.lower() or ".png"
        dest = (assets_dir / f"asset_{uuid.uuid4().hex[:12]}{ext}").resolve()
        if assets_dir not in dest.parents or not src_file.is_file():
            return None
        shutil.copy2(src_file, dest)
        w, h = probe_image_dimensions(dest) if ext in KEYFRAME_IMAGE_EXTENSIONS else (None, None)
        mime = "image/svg+xml" if ext == ".svg" else (mimetypes.guess_type(str(dest))[0] or "image/png")
        rel = dest.relative_to(REPO_ROOT).as_posix()
        return add_image_asset(
            project_id=project_id,
            file_path=rel,
            original_filename=original_filename or src_file.name,
            source_type=source_type,
            mime_type=mime,
            width=w,
            height=h,
            size_bytes=dest.stat().st_size,
            label=label,
            character_id=character_id,
        )
    except Exception as exc:
        logger.warning("Failed archiving image asset for %s: %s", project_id, exc)
        return None


@app.get("/system/providers")
async def get_system_providers() -> dict[str, Any]:
    return {
        "video_providers": list_registered_video_providers(),
        "image_providers": [
            {
                "provider_id": "mock",
                "label": "Mock Placeholder Card",
                "source_type": "mock_placeholder",
                "is_ai_generated": False,
                "is_paid": False,
            }
        ],
        "camera_movements": list(SUPPORTED_CAMERA_MOVEMENTS),
        "transitions": list(SUPPORTED_TRANSITIONS),
        "vfx_keys": list(SUPPORTED_VFX_KEYS),
        "production_modes": sorted(VALID_PRODUCTION_MODES),
        "aspect_ratios": sorted(VALID_ASPECT_RATIOS),
    }


@app.patch("/projects/{project_id}/settings")
async def patch_project_settings(
    project_id: str,
    payload: ProjectSettingsRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    mode = payload.production_mode.strip().lower() if payload.production_mode is not None else None
    if mode is not None and mode not in VALID_PRODUCTION_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported production_mode. Allowed: {', '.join(sorted(VALID_PRODUCTION_MODES))}.",
        )
    ratio = payload.aspect_ratio.strip() if payload.aspect_ratio is not None else None
    if ratio is not None and ratio not in VALID_ASPECT_RATIOS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported aspect_ratio. Allowed: {', '.join(sorted(VALID_ASPECT_RATIOS))}.",
        )
    fields_set = payload.model_fields_set
    updated = update_project_settings(
        project_id,
        production_mode=mode,
        aspect_ratio=ratio,
        offline_mode=payload.offline_mode,
        budget_limit_usd=payload.budget_limit_usd,
        clear_budget_limit=("budget_limit_usd" in fields_set and payload.budget_limit_usd is None),
        budget_warn_usd=payload.budget_warn_usd,
        clear_budget_warn=("budget_warn_usd" in fields_set and payload.budget_warn_usd is None),
    )
    return updated  # type: ignore[return-value]


@app.get("/projects/{project_id}/render/estimate")
async def estimate_project_render(
    project_id: str,
    scene_number: int | None = None,
    provider: str = "ffmpeg",
) -> dict[str, Any]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    mode = str(project.get("production_mode") or "free_local").lower()
    ratio = str(project.get("aspect_ratio") or "16:9")
    scenes = (
        [s for s in list_scenes(project_id) if int(s["scene_number"]) == scene_number]
        if scene_number is not None
        else list_scenes(project_id)
    )
    total_dur = sum(float(s.get("duration_seconds") or 5) for s in scenes)
    if provider.strip().lower() == "runway" and mode == "premium":
        rw_est = sum((10 if float(s.get("duration_seconds") or 5) >= 8 else 5) * 0.05 for s in scenes)
        return {
            "project_id": project_id,
            "production_mode": mode,
            "provider": "runway",
            "is_paid": True,
            "approval_required": True,
            "scenes_count": len(scenes),
            "total_duration_seconds": total_dur,
            "estimated_usd": round(rw_est, 2),
            "notes": "Estimated (verify with provider dashboard).",
        }
    return FFmpegLocalVideoProvider().estimate_cost(total_dur, ratio) | {
        "project_id": project_id,
        "production_mode": mode,
        "approval_required": False,
        "scenes_count": len(scenes),
    }


@app.get("/projects/{project_id}/usage")
async def fetch_project_usage(project_id: str) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return get_provider_usage_summary(project_id)


@app.get("/projects/{project_id}/assets")
async def get_project_assets(
    project_id: str,
    source_type: str | None = None,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return list_image_assets(project_id, source_type=source_type)


@app.post("/projects/{project_id}/assets/upload", status_code=201)
async def upload_project_asset(
    project_id: str,
    file: UploadFile = File(...),
    label: str | None = Form(default=None),
    character_id: int | None = Form(default=None),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        if get_project(project_id) is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded asset must have a filename.")
        safe_name = Path(file.filename).name
        ext = Path(safe_name).suffix.lower()
        if ext not in KEYFRAME_IMAGE_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .png, .jpg, and .jpeg images are allowed.")
        data = await file.read()
        ok, reason = validate_image_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        assets_dir = (project_dir / "assets").resolve()
        assets_dir.mkdir(parents=True, exist_ok=True)
        dest = (assets_dir / f"asset_{uuid.uuid4().hex[:12]}{ext}").resolve()
        _atomic_write_bytes(dest, data, prefix=".asset_")
        w, h = await asyncio.to_thread(probe_image_dimensions, dest)
        mime = mimetypes.guess_type(str(dest))[0] or "image/png"
        rel = dest.relative_to(REPO_ROOT).as_posix()
        return add_image_asset(
            project_id=project_id,
            file_path=rel,
            original_filename=safe_name,
            source_type="imported",
            mime_type=mime,
            width=w,
            height=h,
            size_bytes=dest.stat().st_size,
            label=_clean_optional_text(label),
            character_id=character_id,
        )
    finally:
        await file.close()


@app.get("/projects/{project_id}/assets/media/{filename}")
async def get_asset_media(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_name = _validate_filename(filename)
    assets_dir = (project_dir / "assets").resolve()
    target = (assets_dir / safe_name).resolve()
    if assets_dir not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Asset image not found.")
    media_type = "image/svg+xml" if target.suffix.lower() == ".svg" else (
        mimetypes.guess_type(str(target))[0] or "image/png"
    )
    return FileResponse(target, media_type=media_type)


@app.post("/projects/{project_id}/assets/{asset_id}/assign")
async def assign_asset_to_target(
    project_id: str,
    asset_id: int,
    payload: AssetAssignRequest,
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    asset = get_image_asset(project_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found.")
    src = (REPO_ROOT.resolve() / str(asset["file_path"])).resolve()
    if project_dir not in src.parents or not src.is_file():
        raise HTTPException(status_code=404, detail="Asset file missing on disk.")

    target_kind = payload.target.strip().lower()
    if target_kind == "scene":
        if payload.scene_number is None or payload.scene_number < 1:
            raise HTTPException(status_code=400, detail="scene_number required.")
        if get_scene(project_id, payload.scene_number) is None:
            raise HTTPException(status_code=404, detail=f"Scene {payload.scene_number} not found.")
        kf_dir = (project_dir / "keyframes").resolve()
        kf_dir.mkdir(parents=True, exist_ok=True)
        dst = (kf_dir / f"scene_{payload.scene_number}{src.suffix}").resolve()
        shutil.copy2(src, dst)
        _remove_superseded_files(kf_dir, f"scene_{payload.scene_number}", dst, (".png", ".jpg", ".jpeg", ".svg"))
        rel = dst.relative_to(REPO_ROOT).as_posix()
        updated = update_scene_keyframe(project_id, payload.scene_number, rel, keyframe_source=asset["source_type"])
        return {"assigned_to": "scene", "scene": updated}
    if target_kind == "shot":
        if payload.shot_id is None:
            raise HTTPException(status_code=400, detail="shot_id required.")
        if get_shot(project_id, payload.shot_id) is None:
            raise HTTPException(status_code=404, detail=f"Shot {payload.shot_id} not found.")
        shots_dir = (project_dir / "shots").resolve()
        shots_dir.mkdir(parents=True, exist_ok=True)
        dst = (shots_dir / f"shot_{payload.shot_id}{src.suffix}").resolve()
        shutil.copy2(src, dst)
        _remove_superseded_files(shots_dir, f"shot_{payload.shot_id}", dst, (".png", ".jpg", ".jpeg", ".svg"))
        rel = dst.relative_to(REPO_ROOT).as_posix()
        updated = update_shot_keyframe(project_id, payload.shot_id, rel, keyframe_source=asset["source_type"])
        return {"assigned_to": "shot", "shot": updated}
    raise HTTPException(status_code=400, detail="target must be 'scene' or 'shot'.")


@app.delete("/projects/{project_id}/assets/{asset_id}")
async def remove_project_asset(project_id: str, asset_id: int) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    deleted = delete_image_asset(project_id, asset_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found.")
    raw = deleted.get("file_path")
    if raw:
        cand = (REPO_ROOT.resolve() / str(raw)).resolve()
        if project_dir in cand.parents and cand.is_file():
            try:
                cand.unlink()
            except OSError as exc:
                logger.warning("Failed removing asset file %s: %s", raw, exc)
    return {"deleted": True, "asset_id": asset_id}


# ===========================================================================
# Milestone E — Music Controls, Ducking, SFX Timeline & Audio Licensing
# ===========================================================================

SFX_CATEGORIES = {
    "impact",
    "footsteps",
    "rain",
    "wind",
    "door",
    "movement",
    "environment",
    "custom",
}


class MusicSettingsRequest(BaseModel):
    music_volume: float | None = Field(default=None, ge=0.0, le=1.0)
    music_start_sec: float | None = Field(default=None, ge=0.0)
    music_end_sec: float | None = None
    music_fade_in_sec: float | None = Field(default=None, ge=0.0, le=15.0)
    music_fade_out_sec: float | None = Field(default=None, ge=0.0, le=15.0)
    music_loop: bool | None = None
    music_ducking_enabled: bool | None = None
    music_duck_amount: float | None = Field(default=None, ge=0.1, le=0.95)


class SfxUpdateRequest(BaseModel):
    scene_number: int | None = Field(default=None, ge=1)
    shot_id: int | None = None
    category: str | None = None
    label: str | None = None
    start_seconds: float | None = Field(default=None, ge=0.0)
    volume: float | None = Field(default=None, ge=0.0, le=1.5)
    fade_in_sec: float | None = Field(default=None, ge=0.0, le=10.0)
    fade_out_sec: float | None = Field(default=None, ge=0.0, le=10.0)


class AudioLicenseCreateRequest(BaseModel):
    media_role: str = Field(..., min_length=1)
    file_path: str | None = None
    original_filename: str | None = None
    source: str | None = None
    creator: str | None = None
    license_type: str = "unknown"
    usage_restrictions: str | None = None
    attribution_text: str | None = None


class AudioLicenseUpdateRequest(BaseModel):
    media_role: str | None = None
    file_path: str | None = None
    original_filename: str | None = None
    source: str | None = None
    creator: str | None = None
    license_type: str | None = None
    usage_restrictions: str | None = None
    attribution_text: str | None = None


def _resolve_scene_sfx_events(
    all_sfx: list[dict[str, Any]],
    scene_number: int,
    repo_root: Path,
) -> list[dict[str, Any]]:
    resolved: list[dict[str, Any]] = []
    for ev in all_sfx:
        if int(ev.get("scene_number") or 0) != scene_number:
            continue
        raw = ev.get("file_path")
        if not raw:
            continue
        cand = (repo_root / str(raw)).resolve()
        if repo_root in cand.parents and cand.is_file():
            copy_ev = dict(ev)
            copy_ev["file_path"] = str(cand)
            resolved.append(copy_ev)
    return resolved


def _build_credits_text(licenses: list[dict[str, Any]]) -> str:
    if not licenses:
        return "No audio license records saved for this project.\n"
    lines = ["Audio Credits & Licensing Records", "=" * 34, ""]
    for lic in licenses:
        name = lic.get("original_filename") or lic.get("file_path") or "(unnamed asset)"
        role = str(lic.get("media_role") or "audio").upper()
        lines.append(f"[{role}] {name}")
        if lic.get("creator"):
            lines.append(f"  Creator: {lic['creator']}")
        if lic.get("source"):
            lines.append(f"  Source: {lic['source']}")
        lines.append(f"  License: {lic.get('license_type') or 'unknown'}")
        if lic.get("usage_restrictions"):
            lines.append(f"  Restrictions: {lic['usage_restrictions']}")
        if lic.get("attribution_text"):
            lines.append(f"  Attribution: {lic['attribution_text']}")
        lines.append("")
    return "\n".join(lines)


def _write_project_credits_file(project_id: str, exports_dir: Path) -> None:
    licenses = list_audio_licenses(project_id)
    if not licenses:
        return
    try:
        exports_dir.mkdir(parents=True, exist_ok=True)
        credits_file = (exports_dir / "credits.txt").resolve()
        if exports_dir in credits_file.parents:
            credits_file.write_text(_build_credits_text(licenses), encoding="utf-8")
    except OSError as exc:
        logger.warning("Failed writing credits.txt for %s: %s", project_id, exc)


@app.patch("/projects/{project_id}/music/settings")
async def patch_project_music_settings(
    project_id: str,
    payload: MusicSettingsRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    updates = payload.model_dump(exclude_unset=True)
    updated = update_project_music_settings(project_id, **updates)
    return updated  # type: ignore[return-value]


@app.get("/projects/{project_id}/music/media/{filename}")
async def get_project_music_media(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_name = _validate_filename(filename)
    music_dir = (project_dir / "music").resolve()
    target = (music_dir / safe_name).resolve()
    if music_dir not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Music file not found.")
    media_type = "audio/mpeg" if target.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(target, media_type=media_type)


@app.get("/projects/{project_id}/sfx")
async def get_project_sfx(
    project_id: str,
    scene_number: int | None = None,
) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return list_sfx_events(project_id, scene_number=scene_number)


@app.post("/projects/{project_id}/sfx/upload", status_code=201)
async def upload_project_sfx_event(
    project_id: str,
    file: UploadFile = File(...),
    scene_number: int = Form(...),
    shot_id: int | None = Form(default=None),
    category: str = Form(default="custom"),
    label: str | None = Form(default=None),
    start_seconds: float = Form(default=0.0),
    volume: float = Form(default=0.6),
    fade_in_sec: float = Form(default=0.0),
    fade_out_sec: float = Form(default=0.0),
) -> dict[str, Any]:
    try:
        project_dir = _resolve_project_dir(project_id)
        if get_project(project_id) is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        if scene_number < 1 or get_scene(project_id, scene_number) is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded SFX file must have a filename.")
        safe_name = Path(file.filename).name
        ext = Path(safe_name).suffix.lower()
        if ext not in AUDIO_UPLOAD_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only .mp3 and .wav SFX files are allowed.")
        data = await file.read()
        ok, reason = _validate_audio_upload_bytes(data, ext)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        cat = (category or "custom").strip().lower()
        if cat not in SFX_CATEGORIES:
            cat = "custom"
        sfx_dir = (project_dir / "sfx").resolve()
        sfx_dir.mkdir(parents=True, exist_ok=True)
        dest = (sfx_dir / f"sfx_{uuid.uuid4().hex[:12]}{ext}").resolve()
        _atomic_write_bytes(dest, data, prefix=".sfx_")
        rel = dest.relative_to(REPO_ROOT).as_posix()
        return add_sfx_event(
            project_id=project_id,
            scene_number=scene_number,
            file_path=rel,
            shot_id=shot_id,
            original_filename=safe_name,
            category=cat,
            label=_clean_optional_text(label),
            start_seconds=start_seconds,
            volume=volume,
            fade_in_sec=fade_in_sec,
            fade_out_sec=fade_out_sec,
        )
    finally:
        await file.close()


@app.patch("/projects/{project_id}/sfx/{sfx_id}")
async def edit_project_sfx_event(
    project_id: str,
    sfx_id: int,
    payload: SfxUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    updates = payload.model_dump(exclude_unset=True)
    if "category" in updates and updates["category"] is not None:
        cat = str(updates["category"]).strip().lower()
        updates["category"] = cat if cat in SFX_CATEGORIES else "custom"
    updated = update_sfx_event(project_id, sfx_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"SFX event {sfx_id} not found.")
    return updated


@app.delete("/projects/{project_id}/sfx/{sfx_id}")
async def remove_project_sfx_event(project_id: str, sfx_id: int) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    deleted = delete_sfx_event(project_id, sfx_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"SFX event {sfx_id} not found.")
    raw = deleted.get("file_path")
    if raw:
        cand = (REPO_ROOT.resolve() / str(raw)).resolve()
        if project_dir in cand.parents and cand.is_file():
            try:
                cand.unlink()
            except OSError as exc:
                logger.warning("Failed removing SFX file %s: %s", raw, exc)
    return {"deleted": True, "sfx_id": sfx_id}


@app.get("/projects/{project_id}/sfx/media/{filename}")
async def get_project_sfx_media(project_id: str, filename: str) -> FileResponse:
    project_dir = _resolve_project_dir(project_id)
    safe_name = _validate_filename(filename)
    sfx_dir = (project_dir / "sfx").resolve()
    target = (sfx_dir / safe_name).resolve()
    if sfx_dir not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="SFX file not found.")
    media_type = "audio/mpeg" if target.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(target, media_type=media_type)


@app.get("/projects/{project_id}/audio/licenses")
async def get_project_audio_licenses(project_id: str) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return list_audio_licenses(project_id)


@app.post("/projects/{project_id}/audio/licenses", status_code=201)
async def create_project_audio_license(
    project_id: str,
    payload: AudioLicenseCreateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return add_audio_license(
        project_id=project_id,
        media_role=payload.media_role,
        file_path=_clean_optional_text(payload.file_path),
        original_filename=_clean_optional_text(payload.original_filename),
        source=_clean_optional_text(payload.source),
        creator=_clean_optional_text(payload.creator),
        license_type=payload.license_type,
        usage_restrictions=_clean_optional_text(payload.usage_restrictions),
        attribution_text=_clean_optional_text(payload.attribution_text),
    )


@app.patch("/projects/{project_id}/audio/licenses/{license_id}")
async def edit_project_audio_license(
    project_id: str,
    license_id: int,
    payload: AudioLicenseUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    updates = payload.model_dump(exclude_unset=True)
    updated = update_audio_license(project_id, license_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Audio license {license_id} not found.")
    return updated


@app.delete("/projects/{project_id}/audio/licenses/{license_id}")
async def remove_project_audio_license(project_id: str, license_id: int) -> dict[str, Any]:
    _validate_project_id(project_id)
    deleted = delete_audio_license(project_id, license_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"Audio license {license_id} not found.")
    return {"deleted": True, "license_id": license_id}


# ===========================================================================
# Milestone F — Subtitles, Export Settings & Final Export Validation
# ===========================================================================

_FORBIDDEN_WIN_DIRS = ("windows", "program files", "program files (x86)", "programdata", "system32")


def _validate_export_output_dir(raw_dir: str | None) -> str | None:
    if raw_dir is None or not str(raw_dir).strip():
        return None
    p = Path(str(raw_dir).strip()).resolve()
    if p == p.parent:
        raise HTTPException(status_code=400, detail="Output directory cannot be a drive root.")
    parts_lower = {part.lower() for part in p.parts}
    if any(forbidden in parts_lower for forbidden in _FORBIDDEN_WIN_DIRS):
        raise HTTPException(status_code=400, detail="Output directory cannot be inside a system folder.")
    if not p.exists() or not p.is_dir():
        raise HTTPException(status_code=400, detail="Selected output directory does not exist.")
    return str(p)


def _copy_export_to_output_dir(output_file: Path, raw_dir: str) -> tuple[str | None, str | None]:
    try:
        dest_dir = Path(raw_dir).resolve()
        if dest_dir == dest_dir.parent or not dest_dir.is_dir():
            return None, "Configured export output directory is invalid or missing."
        dest_file = dest_dir / f"{output_file.parent.parent.name}_final.mp4"
        tmp_dest = dest_dir / f".tmp_{output_file.parent.parent.name}_{uuid.uuid4().hex[:8]}.mp4"
        shutil.copy2(output_file, tmp_dest)
        os.replace(tmp_dest, dest_file)
        return str(dest_file), None
    except OSError as exc:
        return None, f"Failed copying export to output directory: {exc}"


class SubtitleGenerateRequest(BaseModel):
    include_speaker_prefix: bool | None = None
    pause_seconds: float | None = Field(default=None, ge=0.0, le=2.0)


class SubtitleCueCreateRequest(BaseModel):
    scene_number: int = Field(..., ge=1)
    start_seconds: float = Field(..., ge=0.0)
    end_seconds: float = Field(..., gt=0.0)
    text: str = Field(..., min_length=1)
    speaker: str | None = None
    position: str = "bottom"


class SubtitleCueUpdateRequest(BaseModel):
    scene_number: int | None = Field(default=None, ge=1)
    start_seconds: float | None = Field(default=None, ge=0.0)
    end_seconds: float | None = Field(default=None, gt=0.0)
    text: str | None = None
    speaker: str | None = None
    position: str | None = None


class ExportSettingsRequest(BaseModel):
    export_resolution: str | None = None
    export_fps: int | None = None
    export_crf: int | None = Field(default=None, ge=18, le=32)
    export_audio_bitrate: str | None = None
    export_output_dir: str | None = None
    subtitle_mode: str | None = None
    subtitle_style: dict[str, Any] | None = None


class ExportValidateRequest(BaseModel):
    thorough: bool = False


@app.get("/projects/{project_id}/subtitles")
async def get_project_subtitles(project_id: str) -> list[dict[str, Any]]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return list_subtitles(project_id)


@app.post("/projects/{project_id}/subtitles/generate")
async def generate_project_subtitles(
    project_id: str,
    payload: SubtitleGenerateRequest | None = None,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    scenes = list_scenes(project_id)
    characters = list_characters(project_id)
    pause_override = payload.pause_seconds if payload else None
    generated = generate_subtitles_for_project(scenes, characters, pause_seconds=pause_override)
    saved = replace_subtitles(project_id, generated)
    if payload and payload.include_speaker_prefix is not None:
        style = normalize_subtitle_style(project.get("subtitle_style"))
        style["include_speaker_prefix"] = bool(payload.include_speaker_prefix)
        update_project_export_settings(project_id, subtitle_style=style)
    return {"cue_count": len(saved), "cues": saved}


@app.post("/projects/{project_id}/subtitles", status_code=201)
async def create_project_subtitle_cue(
    project_id: str,
    payload: SubtitleCueCreateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    pos = payload.position.strip().lower()
    if pos not in {"bottom", "middle", "top"}:
        pos = "bottom"
    return add_subtitle_cue(
        project_id,
        scene_number=payload.scene_number,
        start_seconds=payload.start_seconds,
        end_seconds=payload.end_seconds,
        text=payload.text.strip(),
        speaker=_clean_optional_text(payload.speaker),
        position=pos,
    )


@app.patch("/projects/{project_id}/subtitles/{cue_id}")
async def edit_project_subtitle_cue(
    project_id: str,
    cue_id: int,
    payload: SubtitleCueUpdateRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    updates = payload.model_dump(exclude_unset=True)
    if "position" in updates and updates["position"] is not None:
        p = str(updates["position"]).strip().lower()
        updates["position"] = p if p in {"bottom", "middle", "top"} else "bottom"
    if "text" in updates and updates["text"] is not None:
        updates["text"] = str(updates["text"]).strip()
    updated = update_subtitle_cue(project_id, cue_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Subtitle cue {cue_id} not found.")
    return updated


@app.delete("/projects/{project_id}/subtitles/{cue_id}")
async def remove_project_subtitle_cue(project_id: str, cue_id: int) -> dict[str, Any]:
    _validate_project_id(project_id)
    deleted = delete_subtitle_cue(project_id, cue_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"Subtitle cue {cue_id} not found.")
    return {"deleted": True, "cue_id": cue_id}


@app.get("/projects/{project_id}/subtitles/export")
async def download_project_subtitles(
    project_id: str,
    format: str = "srt",
) -> Response:
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    cues = list_subtitles(project_id)
    style = normalize_subtitle_style(project.get("subtitle_style"))
    fmt = (format or "srt").strip().lower()
    if fmt == "ass":
        out_w, out_h = parse_resolution(str(project.get("export_resolution") or "1280x720"))
        content = export_ass(cues, style, play_res_x=out_w, play_res_y=out_h)
        return Response(
            content=content,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{project_id}.ass"'},
        )
    content = export_srt(cues, include_speaker_prefix=bool(style.get("include_speaker_prefix")))
    return Response(
        content=content,
        media_type="application/x-subrip; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{project_id}.srt"'},
    )


@app.patch("/projects/{project_id}/export/settings")
async def patch_project_export_settings(
    project_id: str,
    payload: ExportSettingsRequest,
) -> dict[str, Any]:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "export_resolution" in updates and updates["export_resolution"] is not None:
        if updates["export_resolution"] not in SUPPORTED_EXPORT_RESOLUTIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported export_resolution. Allowed: {', '.join(SUPPORTED_EXPORT_RESOLUTIONS)}.",
            )
    if "export_fps" in updates and updates["export_fps"] is not None:
        if int(updates["export_fps"]) not in SUPPORTED_EXPORT_FPS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported export_fps. Allowed: {', '.join(str(x) for x in SUPPORTED_EXPORT_FPS)}.",
            )
    if "export_audio_bitrate" in updates and updates["export_audio_bitrate"] is not None:
        if str(updates["export_audio_bitrate"]).lower() not in SUPPORTED_AUDIO_BITRATES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported export_audio_bitrate. Allowed: {', '.join(SUPPORTED_AUDIO_BITRATES)}.",
            )
    if "export_output_dir" in updates:
        updates["export_output_dir"] = _validate_export_output_dir(updates["export_output_dir"])
    if "subtitle_mode" in updates and updates["subtitle_mode"] is not None:
        sm = str(updates["subtitle_mode"]).strip().lower()
        if sm not in {"none", "burn_in", "soft_sub"}:
            raise HTTPException(status_code=400, detail="subtitle_mode must be none, burn_in, or soft_sub.")
        updates["subtitle_mode"] = sm
    if "subtitle_style" in updates and updates["subtitle_style"] is not None:
        updates["subtitle_style"] = normalize_subtitle_style(updates["subtitle_style"])
    updated = update_project_export_settings(project_id, **updates)
    return updated  # type: ignore[return-value]


@app.post("/projects/{project_id}/export/validate")
async def validate_project_export(
    project_id: str,
    payload: ExportValidateRequest | None = None,
) -> dict[str, Any]:
    project_dir = _resolve_project_dir(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    mp4_file = (project_dir / "exports" / "final.mp4").resolve()
    cues = list_subtitles(project_id)
    raw_scenes = list_scenes(project_id)
    expected_dur = sum(float(s.get("duration_seconds") or 0) for s in raw_scenes) or None
    report = await asyncio.to_thread(
        validate_exported_video,
        mp4_file,
        cues=cues,
        expected_resolution=str(project.get("export_resolution") or "1280x720"),
        expected_duration=expected_dur,
        thorough=bool(payload.thorough) if payload else False,
    )
    save_export_validation(project_id, report)
    return report


# ===========================================================================
# Milestone H — Unified Provider Registry, Ping Health, Usage Export & Monthly
# ===========================================================================


@app.get("/system/providers/all")
async def get_all_system_providers() -> dict[str, Any]:
    return {"providers": list_all_providers()}


@app.post("/system/providers/{provider_id}/ping")
async def ping_system_provider(
    provider_id: str,
    x_gemini_key: str | None = Header(default=None, alias="X-Gemini-Key"),
    x_groq_key: str | None = Header(default=None, alias="X-Groq-Key"),
    x_elevenlabs_key: str | None = Header(default=None, alias="X-ElevenLabs-Key"),
    x_runway_key: str | None = Header(default=None, alias="X-Runway-Key"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    offline = isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
    return await asyncio.to_thread(
        ping_provider,
        provider_id,
        gemini_key=x_gemini_key,
        groq_key=x_groq_key,
        elevenlabs_key=x_elevenlabs_key,
        runway_key=x_runway_key,
        offline_mode=offline,
    )


@app.get("/projects/{project_id}/usage/export")
async def export_project_usage(
    project_id: str,
    format: str = "json",
) -> Response:
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    summary = get_provider_usage_summary(project_id)
    if (format or "json").strip().lower() == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "id",
            "project_id",
            "domain",
            "provider",
            "model",
            "scene_number",
            "duration_seconds",
            "estimated_cost_usd",
            "status",
            "created_at",
        ])
        for entry in summary.get("entries") or []:
            writer.writerow([
                entry.get("id"),
                entry.get("project_id"),
                entry.get("domain") or "video",
                entry.get("provider"),
                entry.get("model") or "",
                entry.get("scene_number") or "",
                entry.get("duration_seconds") or 0.0,
                entry.get("estimated_cost_usd") or 0.0,
                entry.get("status"),
                entry.get("created_at"),
            ])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{project_id}_usage.csv"'},
        )
    return Response(
        content=json.dumps(summary, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{project_id}_usage.json"'},
    )


@app.get("/system/usage/monthly")
async def get_system_monthly_usage(month: str | None = None) -> dict[str, Any]:
    return get_monthly_usage_summary(year_month=month)


_SAFE_CACHE_EXTENSIONS = {".png", ".mp4", ".part", ".tmp"}


class CacheClearRequest(BaseModel):
    clear_thumbs: bool = True
    clear_export_cache: bool = True


def _resolve_project_cache_dirs(project_id: str) -> tuple[Path, Path, Path]:
    project_dir = _resolve_project_dir(project_id)
    thumbs_dir = (project_dir / "characters" / ".thumbs").resolve()
    export_cache_dir = (project_dir / "exports" / ".cache").resolve()
    return project_dir, thumbs_dir, export_cache_dir


def _scan_cache_dir(project_dir: Path, cache_dir: Path) -> tuple[int, int]:
    """Read-only scan of direct files inside a contained cache directory."""
    if project_dir not in cache_dir.parents or not cache_dir.is_dir():
        return 0, 0
    file_count = 0
    total_bytes = 0
    try:
        for entry in cache_dir.iterdir():
            if not entry.is_file() or entry.is_symlink():
                continue
            resolved = entry.resolve()
            if cache_dir not in resolved.parents:
                continue
            try:
                total_bytes += resolved.stat().st_size
                file_count += 1
            except OSError:
                continue
    except OSError:
        return 0, 0
    return file_count, total_bytes


def _clear_cache_dir(project_dir: Path, cache_dir: Path) -> tuple[int, int, int]:
    """Delete only safe cache files directly inside a contained cache directory."""
    if project_dir not in cache_dir.parents or not cache_dir.is_dir():
        return 0, 0, 0
    deleted = 0
    freed = 0
    skipped = 0
    for entry in list(cache_dir.iterdir()):
        if not entry.is_file() or entry.is_symlink():
            skipped += 1
            continue
        resolved = entry.resolve()
        if cache_dir not in resolved.parents or resolved.suffix.lower() not in _SAFE_CACHE_EXTENSIONS:
            skipped += 1
            continue
        try:
            size = resolved.stat().st_size
            resolved.unlink()
            deleted += 1
            freed += size
        except OSError as exc:
            logger.warning("Failed deleting cache file %s: %s", resolved.name, exc)
            skipped += 1
    return deleted, freed, skipped


def _count_active_project_jobs(project_id: str) -> int:
    jobs = list_jobs(project_id)
    return sum(1 for j in jobs if str(j.get("status") or "").lower() in {"queued", "running"})


@app.get("/projects/{project_id}/cache")
async def get_project_cache_info(project_id: str) -> dict[str, Any]:
    """Read-only report of regenerable thumbnail and export-segment cache usage."""
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    project_dir, thumbs_dir, export_cache_dir = _resolve_project_cache_dirs(project_id)
    thumbs_files, thumbs_bytes = _scan_cache_dir(project_dir, thumbs_dir)
    export_files, export_bytes = _scan_cache_dir(project_dir, export_cache_dir)
    return {
        "project_id": project_id,
        "thumbs_files": thumbs_files,
        "thumbs_bytes": thumbs_bytes,
        "export_cache_files": export_files,
        "export_cache_bytes": export_bytes,
        "total_bytes": thumbs_bytes + export_bytes,
        "active_jobs_count": _count_active_project_jobs(project_id),
    }


@app.post("/projects/{project_id}/cache/clear")
async def clear_project_cache(
    project_id: str,
    payload: CacheClearRequest = Body(default=CacheClearRequest()),
) -> dict[str, Any]:
    """Safely remove regenerable cache files only when no project jobs are queued/running."""
    _validate_project_id(project_id)
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    active_jobs = _count_active_project_jobs(project_id)
    if active_jobs > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot clear cache while {active_jobs} job(s) are queued or running for '{project_id}'.",
        )
    project_dir, thumbs_dir, export_cache_dir = _resolve_project_cache_dirs(project_id)
    deleted = 0
    freed = 0
    skipped = 0
    if payload.clear_thumbs:
        d, f, s = _clear_cache_dir(project_dir, thumbs_dir)
        deleted += d
        freed += f
        skipped += s
    if payload.clear_export_cache:
        d, f, s = _clear_cache_dir(project_dir, export_cache_dir)
        deleted += d
        freed += f
        skipped += s
    _, thumbs_after = _scan_cache_dir(project_dir, thumbs_dir)
    _, export_after = _scan_cache_dir(project_dir, export_cache_dir)
    remaining = thumbs_after + export_after
    logger.info(
        "Cleared cache for project=%s deleted=%d freed_bytes=%d skipped=%d remaining_bytes=%d",
        project_id,
        deleted,
        freed,
        skipped,
        remaining,
    )
    return {
        "project_id": project_id,
        "deleted_files": deleted,
        "freed_bytes": freed,
        "remaining_bytes": remaining,
        "skipped_files": skipped,
    }


_STAGED_FILENAME_RE = re.compile(r"^scene_(\d+)_[A-Za-z0-9_-]+\.mp4$")


def _resolve_staging_dir(project_dir: Path) -> Path:
    clips_dir = (project_dir / "clips").resolve()
    staging_dir = (clips_dir / ".staging").resolve()
    if project_dir not in staging_dir.parents:
        raise HTTPException(status_code=400, detail="Invalid staging directory path.")
    return staging_dir


def _staged_meta_path(staging_dir: Path, scene_number: int) -> Path:
    return (staging_dir / f"scene_{int(scene_number)}.meta.json").resolve()


def _validate_staged_filename(staging_dir: Path, raw_name: str) -> Path:
    """Strictly validate a staged clip filename and ensure containment inside staging_dir."""
    cleaned = (raw_name or "").strip()
    if (
        not cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or not _STAGED_FILENAME_RE.match(cleaned)
    ):
        raise HTTPException(status_code=400, detail="Invalid staged clip filename.")
    staged_file = (staging_dir / cleaned).resolve()
    if staging_dir not in staged_file.parents:
        raise HTTPException(status_code=400, detail="Staged clip path escapes staging directory.")
    return staged_file


def _attempt_meta_path(staging_dir: Path, filename: str) -> Path:
    return (staging_dir / f"{Path(filename).stem}.meta.json").resolve()


def _write_staged_clip_meta(
    *,
    staging_dir: Path,
    scene_number: int,
    filename: str,
    provider: str,
    model: str | None,
    estimated_cost_usd: float,
    duration_seconds: float | None,
    task_id: str | None = None,
) -> None:
    staging_dir.mkdir(parents=True, exist_ok=True)
    # Write per-attempt sidecar so earlier attempts remain browsable, plus update
    # legacy scene_{n}.meta.json pointer to newest attempt for backward compatibility.
    attempt_meta = _attempt_meta_path(staging_dir, filename)
    legacy_meta = _staged_meta_path(staging_dir, scene_number)
    if staging_dir not in attempt_meta.parents or staging_dir not in legacy_meta.parents:
        raise HTTPException(status_code=400, detail="Invalid staging metadata path.")
    payload = {
        "scene_number": int(scene_number),
        "filename": filename,
        "provider": provider,
        "model": model,
        "estimated_cost_usd": float(estimated_cost_usd),
        "duration_seconds": duration_seconds,
        "task_id": task_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    for dest in (attempt_meta, legacy_meta):
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=".meta_",
            suffix=".json",
            dir=str(staging_dir),
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            json.dump(payload, tmp, indent=2)
        os.replace(tmp_path, dest)


def _list_staged_clips(staging_dir: Path, scene_number: int) -> list[tuple[dict[str, Any], Path]]:
    """Return all valid staged attempts for scene_number, newest first."""
    if not staging_dir.is_dir():
        return []
    meta_files: list[Path] = []
    meta_files.extend(sorted(staging_dir.glob(f"scene_{int(scene_number)}_*.meta.json")))
    legacy_meta = _staged_meta_path(staging_dir, scene_number)
    if staging_dir in legacy_meta.parents and legacy_meta.is_file():
        meta_files.append(legacy_meta)

    seen: set[str] = set()
    items: list[tuple[dict[str, Any], Path]] = []
    for mp in meta_files:
        if staging_dir not in mp.parents or not mp.is_file():
            continue
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        raw_name = str(data.get("filename") or "").strip()
        staged_file = _validate_staged_filename(staging_dir, raw_name)
        if staged_file.name in seen:
            continue
        if not staged_file.is_file():
            continue
        seen.add(staged_file.name)
        items.append((data, staged_file))

    items.sort(
        key=lambda pair: (str(pair[0].get("created_at") or ""), pair[1].name),
        reverse=True,
    )
    return items


def _read_staged_clip_meta(
    staging_dir: Path,
    scene_number: int,
    filename: str | None = None,
) -> tuple[dict[str, Any] | None, Path | None]:
    if not staging_dir.is_dir():
        return None, None
    clean_name = filename.strip() if isinstance(filename, str) else ""
    if clean_name:
        target = _validate_staged_filename(staging_dir, clean_name)
        attempt_mp = _attempt_meta_path(staging_dir, target.name)
        if staging_dir in attempt_mp.parents and attempt_mp.is_file():
            try:
                data = json.loads(attempt_mp.read_text(encoding="utf-8"))
                if isinstance(data, dict) and target.is_file():
                    return data, target
            except (OSError, json.JSONDecodeError):
                pass
        for data, sf in _list_staged_clips(staging_dir, scene_number):
            if sf.name == target.name:
                return data, sf
        return None, None
    items = _list_staged_clips(staging_dir, scene_number)
    if not items:
        return None, None
    return items[0]


def _remove_single_staged_attempt(staging_dir: Path, scene_number: int, filename: str) -> int:
    """Remove a single staged MP4 and its metadata without touching other attempts."""
    if not staging_dir.is_dir():
        return 0
    target = _validate_staged_filename(staging_dir, filename)
    removed = 0
    for candidate in (target, _attempt_meta_path(staging_dir, target.name)):
        if staging_dir in candidate.parents and candidate.is_file():
            try:
                candidate.unlink()
                removed += 1
            except OSError:
                pass
    legacy_meta = _staged_meta_path(staging_dir, scene_number)
    if staging_dir in legacy_meta.parents and legacy_meta.is_file():
        try:
            legacy_data = json.loads(legacy_meta.read_text(encoding="utf-8"))
            if isinstance(legacy_data, dict) and str(legacy_data.get("filename") or "") == target.name:
                legacy_meta.unlink()
                removed += 1
        except (OSError, json.JSONDecodeError):
            pass
    return removed


def _serialize_staged_clip(scene_number: int, meta: dict[str, Any], staged_file: Path) -> dict[str, Any]:
    return {
        "exists": True,
        "scene_number": scene_number,
        "filename": staged_file.name,
        "size_bytes": staged_file.stat().st_size,
        "provider": meta.get("provider"),
        "model": meta.get("model"),
        "estimated_cost_usd": meta.get("estimated_cost_usd", 0.0),
        "duration_seconds": meta.get("duration_seconds"),
        "task_id": meta.get("task_id"),
        "created_at": meta.get("created_at"),
    }


def _cleanup_scene_staging(staging_dir: Path, scene_number: int, keep_meta: bool = False) -> int:
    if not staging_dir.is_dir():
        return 0
    removed = 0
    if not keep_meta:
        meta_path = _staged_meta_path(staging_dir, scene_number)
        if staging_dir in meta_path.parents and meta_path.is_file():
            try:
                meta_path.unlink()
                removed += 1
            except OSError:
                pass
        for mp in list(staging_dir.glob(f"scene_{int(scene_number)}_*.meta.json")):
            resolved = mp.resolve()
            if staging_dir in resolved.parents and resolved.is_file():
                try:
                    resolved.unlink()
                    removed += 1
                except OSError:
                    pass
    for cand in list(staging_dir.glob(f"scene_{int(scene_number)}_*.mp4")):
        resolved = cand.resolve()
        if staging_dir in resolved.parents and resolved.is_file():
            try:
                resolved.unlink()
                removed += 1
            except OSError:
                pass
    return removed


@app.get("/projects/{project_id}/scenes/{scene_number}/staged-clips")
async def list_staged_scene_clips(project_id: str, scene_number: int) -> dict[str, Any]:
    """Return all staged paid-clip attempts for a scene (newest first)."""
    _validate_project_id(project_id)
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if get_scene(project_id, scene_number) is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    project_dir = _resolve_project_dir(project_id)
    staging_dir = _resolve_staging_dir(project_dir)
    items = _list_staged_clips(staging_dir, scene_number)
    attempts = [_serialize_staged_clip(scene_number, meta, sf) for meta, sf in items]
    return {
        "scene_number": scene_number,
        "count": len(attempts),
        "attempts": attempts,
    }


@app.get("/projects/{project_id}/scenes/{scene_number}/staged-clip")
async def get_staged_scene_clip(project_id: str, scene_number: int) -> dict[str, Any]:
    """Return metadata for a scene's newest staged paid clip, if one exists."""
    _validate_project_id(project_id)
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if get_scene(project_id, scene_number) is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    project_dir = _resolve_project_dir(project_id)
    staging_dir = _resolve_staging_dir(project_dir)
    meta, staged_file = _read_staged_clip_meta(staging_dir, scene_number)
    if meta is None or staged_file is None:
        return {"exists": False, "scene_number": scene_number}
    return _serialize_staged_clip(scene_number, meta, staged_file)


@app.get("/projects/{project_id}/scenes/{scene_number}/staged-clip/file")
async def get_staged_scene_clip_file(
    project_id: str,
    scene_number: int,
    filename: str | None = None,
) -> FileResponse:
    """Read-only endpoint serving a scene's staged paid MP4 inside clips/.staging/."""
    _validate_project_id(project_id)
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if get_scene(project_id, scene_number) is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    project_dir = _resolve_project_dir(project_id)
    staging_dir = _resolve_staging_dir(project_dir)
    meta, staged_file = _read_staged_clip_meta(staging_dir, scene_number, filename=filename)
    if meta is None or staged_file is None:
        raise HTTPException(status_code=404, detail=f"No staged clip found for scene {scene_number}.")
    if staging_dir not in staged_file.resolve().parents:
        raise HTTPException(status_code=400, detail="Staged clip path escapes staging directory.")
    return FileResponse(staged_file, media_type="video/mp4", filename=staged_file.name)


@app.post("/projects/{project_id}/scenes/{scene_number}/staged-clip/accept")
async def accept_staged_scene_clip(
    project_id: str,
    scene_number: int,
    filename: str | None = None,
) -> dict[str, Any]:
    """Atomically promote a scene's staged paid clip to clips/scene_{n}.mp4."""
    _validate_project_id(project_id)
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if get_scene(project_id, scene_number) is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    project_dir = _resolve_project_dir(project_id)
    clips_dir = (project_dir / "clips").resolve()
    staging_dir = _resolve_staging_dir(project_dir)
    meta, staged_file = _read_staged_clip_meta(staging_dir, scene_number, filename=filename)
    if meta is None or staged_file is None:
        raise HTTPException(status_code=404, detail=f"No staged clip found for scene {scene_number}.")

    accepted_name = staged_file.name
    clips_dir.mkdir(parents=True, exist_ok=True)
    target_clip = (clips_dir / f"scene_{scene_number}.mp4").resolve()
    if clips_dir not in target_clip.parents:
        raise HTTPException(status_code=400, detail="Invalid clip destination path.")
    try:
        os.replace(staged_file, target_clip)
    except PermissionError as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot replace {target_clip.name} while another app holds it open.",
        ) from exc

    rel_clip_path = target_clip.relative_to(REPO_ROOT).as_posix()
    clip_dur = meta.get("duration_seconds")
    if clip_dur is None:
        clip_dur = await asyncio.to_thread(probe_media_duration, target_clip)
    updated_scene = update_scene_clip(
        project_id=project_id,
        scene_number=scene_number,
        clip_path=rel_clip_path,
        clip_duration_seconds=clip_dur,
    )
    _remove_single_staged_attempt(staging_dir, scene_number, accepted_name)
    return {
        "accepted": True,
        "scene_number": scene_number,
        "accepted_filename": accepted_name,
        "clip_path": rel_clip_path,
        "scene": updated_scene,
    }


@app.delete("/projects/{project_id}/scenes/{scene_number}/staged-clip")
async def reject_staged_scene_clip(
    project_id: str,
    scene_number: int,
    filename: str | None = None,
) -> dict[str, Any]:
    """Reject and delete a staged paid-clip attempt without touching others or the active clip."""
    _validate_project_id(project_id)
    if scene_number < 1:
        raise HTTPException(status_code=400, detail="scene_number must be >= 1.")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if get_scene(project_id, scene_number) is None:
        raise HTTPException(status_code=404, detail=f"Scene {scene_number} not found.")
    project_dir = _resolve_project_dir(project_id)
    staging_dir = _resolve_staging_dir(project_dir)
    meta, staged_file = _read_staged_clip_meta(staging_dir, scene_number, filename=filename)
    if meta is None or staged_file is None:
        raise HTTPException(status_code=404, detail=f"No staged clip found for scene {scene_number}.")
    removed = _remove_single_staged_attempt(staging_dir, scene_number, staged_file.name)
    return {
        "rejected": True,
        "scene_number": scene_number,
        "rejected_filename": staged_file.name,
        "removed_files": removed,
    }


@app.post("/projects/{project_id}/videos/runway/cancel/{task_id}")
async def cancel_runway_video_task(
    project_id: str,
    task_id: str,
    x_runway_key: str | None = Header(default=None, alias="X-Runway-Key"),
    x_offline_mode: str | None = Header(default=None, alias="X-Offline-Mode"),
) -> dict[str, Any]:
    """Request cancellation of an in-flight Runway remote task using BYOK X-Runway-Key."""
    _validate_project_id(project_id)
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if not SAFE_ID_PATTERN.match((task_id or "").strip()):
        raise HTTPException(status_code=400, detail="Invalid task_id format.")
    offline = bool(project.get("offline_mode")) or (
        isinstance(x_offline_mode, str) and x_offline_mode.strip().lower() == "true"
    )
    if offline:
        raise HTTPException(
            status_code=409,
            detail="Offline mode is enabled; remote Runway task cancellation is blocked.",
        )
    clean_key = (x_runway_key or "").strip() if isinstance(x_runway_key, str) else ""
    if not clean_key:
        raise HTTPException(
            status_code=400,
            detail="Missing X-Runway-Key header required to cancel a Runway task.",
        )
    rw = RunwayVideoProvider(api_key=clean_key)
    return await asyncio.to_thread(rw.cancel_task, task_id.strip())
