import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "storage" / "studio.db"


class DuplicateJobError(Exception):
    """Raised when an identical queued/running job already exists."""

    def __init__(self, existing_job: dict[str, Any]) -> None:
        super().__init__(
            f"Job '{existing_job.get('job_type')}' is already {existing_job.get('status')} "
            f"for target '{existing_job.get('target_key')}'."
        )
        self.existing_job = existing_job


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection configured with WAL mode, busy timeout, and FKs."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(
    conn: sqlite3.Connection,
    table: str,
    column: str,
    column_def: str,
) -> None:
    existing = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_def}")


_PROJECT_SELECT = """
    SELECT
        project_id,
        title,
        style,
        created_at,
        final_video_path,
        export_stale,
        export_updated_at,
        updated_at,
        music_path,
        music_volume,
        music_start_sec,
        music_end_sec,
        music_fade_in_sec,
        music_fade_out_sec,
        music_loop,
        music_ducking_enabled,
        music_duck_amount,
        production_mode,
        aspect_ratio,
        export_resolution,
        export_fps,
        export_crf,
        export_audio_bitrate,
        export_output_dir,
        subtitle_mode,
        subtitle_style_json,
        last_export_validation_json,
        offline_mode,
        budget_limit_usd,
        budget_warn_usd
    FROM projects
"""

_SCENE_SELECT = """
    SELECT
        id,
        project_id,
        scene_number,
        title,
        narration,
        visual_prompt,
        camera_angle,
        duration_seconds,
        keyframe_path,
        clip_path,
        audio_path,
        clip_stale,
        audio_duration_seconds,
        clip_duration_seconds,
        updated_at,
        character_ids,
        review_status,
        emotion,
        keyframe_source,
        effects_json,
        dialogue_pause_seconds,
        music_path,
        music_volume
    FROM scenes
"""

_SHOT_SELECT = """
    SELECT
        id,
        project_id,
        scene_id,
        shot_number,
        description,
        camera_angle,
        camera_movement,
        duration_seconds,
        keyframe_path,
        clip_path,
        clip_stale,
        dialogue_text,
        sfx_path,
        transition,
        updated_at,
        review_status,
        keyframe_source,
        effects_json
    FROM shots
"""

_JOB_SELECT = """
    SELECT
        job_id,
        project_id,
        job_type,
        target_key,
        status,
        payload_json,
        progress_current,
        progress_total,
        current_step,
        result_json,
        error_message,
        retry_count,
        cancel_requested,
        created_at,
        started_at,
        finished_at,
        updated_at
    FROM jobs
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_character_ids(character_ids: list[int] | None) -> str | None:
    if character_ids is None:
        return None
    cleaned = [int(cid) for cid in character_ids if int(cid) > 0]
    return json.dumps(cleaned)


def _parse_character_ids(raw: Any) -> list[int] | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, list):
        return [int(x) for x in raw]
    try:
        parsed = json.loads(str(raw))
        if isinstance(parsed, list):
            return [int(x) for x in parsed]
    except (ValueError, TypeError):
        return None
    return None


def _normalize_project(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["export_stale"] = bool(data.get("export_stale"))
    vol = data.get("music_volume")
    data["music_volume"] = float(vol) if vol is not None else 0.15
    data["music_start_sec"] = float(data["music_start_sec"]) if data.get("music_start_sec") is not None else 0.0
    data["music_end_sec"] = float(data["music_end_sec"]) if data.get("music_end_sec") is not None else None
    data["music_fade_in_sec"] = float(data["music_fade_in_sec"]) if data.get("music_fade_in_sec") is not None else 0.5
    data["music_fade_out_sec"] = float(data["music_fade_out_sec"]) if data.get("music_fade_out_sec") is not None else 1.5
    data["music_loop"] = bool(data["music_loop"]) if data.get("music_loop") is not None else True
    data["music_ducking_enabled"] = (
        bool(data["music_ducking_enabled"]) if data.get("music_ducking_enabled") is not None else True
    )
    data["music_duck_amount"] = float(data["music_duck_amount"]) if data.get("music_duck_amount") is not None else 0.65
    data["export_resolution"] = str(data.get("export_resolution") or "1280x720")
    data["export_fps"] = int(data["export_fps"]) if data.get("export_fps") is not None else 24
    data["export_crf"] = int(data["export_crf"]) if data.get("export_crf") is not None else 23
    data["export_audio_bitrate"] = str(data.get("export_audio_bitrate") or "128k")
    data["subtitle_mode"] = str(data.get("subtitle_mode") or "none")
    try:
        parsed_style = json.loads(str(data.get("subtitle_style_json") or "{}"))
        data["subtitle_style"] = parsed_style if isinstance(parsed_style, dict) else {}
    except (ValueError, TypeError):
        data["subtitle_style"] = {}
    try:
        raw_val = data.get("last_export_validation_json")
        parsed_val = json.loads(str(raw_val)) if raw_val else None
        data["last_export_validation"] = parsed_val if isinstance(parsed_val, dict) else None
    except (ValueError, TypeError):
        data["last_export_validation"] = None
    data["offline_mode"] = bool(data.get("offline_mode"))
    data["budget_limit_usd"] = (
        float(data["budget_limit_usd"]) if data.get("budget_limit_usd") is not None else None
    )
    data["budget_warn_usd"] = (
        float(data["budget_warn_usd"]) if data.get("budget_warn_usd") is not None else None
    )
    return data


def _parse_effects(raw: Any) -> dict[str, Any]:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _normalize_scene(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["clip_stale"] = bool(data.get("clip_stale"))
    data["character_ids"] = _parse_character_ids(data.get("character_ids"))
    data["effects"] = _parse_effects(data.get("effects_json"))
    return data


def _normalize_shot(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["clip_stale"] = bool(data.get("clip_stale"))
    dur = data.get("duration_seconds")
    data["duration_seconds"] = float(dur) if dur is not None else 3.0
    data["effects"] = _parse_effects(data.get("effects_json"))
    return data


def _normalize_job(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["cancel_requested"] = bool(data.get("cancel_requested"))
    raw_payload = data.get("payload_json")
    try:
        data["payload"] = json.loads(raw_payload) if raw_payload else {}
    except (ValueError, TypeError):
        data["payload"] = {}
    raw_result = data.get("result_json")
    try:
        data["result"] = json.loads(raw_result) if raw_result else None
    except (ValueError, TypeError):
        data["result"] = None
    total = int(data.get("progress_total") or 0)
    current = int(data.get("progress_current") or 0)
    data["progress_percent"] = (
        int(round(min(1.0, max(0.0, current / total)) * 100)) if total > 0 else 0
    )
    return data


def _mark_project_export_stale(conn: sqlite3.Connection, project_id: str) -> None:
    """Flag a project's final export as outdated inside an existing transaction."""
    conn.execute(
        """
        UPDATE projects
        SET export_stale = 1, updated_at = ?
        WHERE project_id = ?
        """,
        (_now_iso(), project_id),
    )


def init_db() -> None:
    """Create SQLite tables and apply safe additive migrations if needed."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                project_id TEXT PRIMARY KEY,
                title TEXT,
                style TEXT,
                created_at TEXT,
                final_video_path TEXT,
                export_stale INTEGER NOT NULL DEFAULT 0,
                export_updated_at TEXT,
                updated_at TEXT
            )
            """
        )
        _ensure_column(conn, "projects", "final_video_path", "TEXT")
        _ensure_column(conn, "projects", "export_stale", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "projects", "export_updated_at", "TEXT")
        _ensure_column(conn, "projects", "updated_at", "TEXT")
        _ensure_column(conn, "projects", "music_path", "TEXT")
        _ensure_column(conn, "projects", "music_volume", "REAL NOT NULL DEFAULT 0.15")
        _ensure_column(conn, "projects", "music_start_sec", "REAL NOT NULL DEFAULT 0.0")
        _ensure_column(conn, "projects", "music_end_sec", "REAL")
        _ensure_column(conn, "projects", "music_fade_in_sec", "REAL NOT NULL DEFAULT 0.5")
        _ensure_column(conn, "projects", "music_fade_out_sec", "REAL NOT NULL DEFAULT 1.5")
        _ensure_column(conn, "projects", "music_loop", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "projects", "music_ducking_enabled", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "projects", "music_duck_amount", "REAL NOT NULL DEFAULT 0.65")
        _ensure_column(conn, "projects", "production_mode", "TEXT NOT NULL DEFAULT 'free_local'")
        _ensure_column(conn, "projects", "aspect_ratio", "TEXT NOT NULL DEFAULT '16:9'")
        _ensure_column(conn, "projects", "export_resolution", "TEXT NOT NULL DEFAULT '1280x720'")
        _ensure_column(conn, "projects", "export_fps", "INTEGER NOT NULL DEFAULT 24")
        _ensure_column(conn, "projects", "export_crf", "INTEGER NOT NULL DEFAULT 23")
        _ensure_column(conn, "projects", "export_audio_bitrate", "TEXT NOT NULL DEFAULT '128k'")
        _ensure_column(conn, "projects", "export_output_dir", "TEXT")
        _ensure_column(conn, "projects", "subtitle_mode", "TEXT NOT NULL DEFAULT 'none'")
        _ensure_column(conn, "projects", "subtitle_style_json", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(conn, "projects", "last_export_validation_json", "TEXT")
        _ensure_column(conn, "projects", "offline_mode", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "projects", "budget_limit_usd", "REAL")
        _ensure_column(conn, "projects", "budget_warn_usd", "REAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subtitles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                scene_number INTEGER NOT NULL,
                cue_index INTEGER NOT NULL,
                start_seconds REAL NOT NULL,
                end_seconds REAL NOT NULL,
                speaker TEXT,
                text TEXT NOT NULL,
                position TEXT NOT NULL DEFAULT 'bottom',
                created_at TEXT,
                updated_at TEXT,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_subtitles_proj_scene
            ON subtitles(project_id, scene_number)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scenes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                scene_number INTEGER,
                title TEXT,
                narration TEXT,
                visual_prompt TEXT,
                camera_angle TEXT,
                duration_seconds INTEGER,
                keyframe_path TEXT,
                clip_path TEXT,
                audio_path TEXT,
                clip_stale INTEGER NOT NULL DEFAULT 0,
                audio_duration_seconds REAL,
                clip_duration_seconds REAL,
                updated_at TEXT,
                character_ids TEXT,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        _ensure_column(conn, "scenes", "keyframe_path", "TEXT")
        _ensure_column(conn, "scenes", "clip_path", "TEXT")
        _ensure_column(conn, "scenes", "audio_path", "TEXT")
        _ensure_column(conn, "scenes", "clip_stale", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "scenes", "audio_duration_seconds", "REAL")
        _ensure_column(conn, "scenes", "clip_duration_seconds", "REAL")
        _ensure_column(conn, "scenes", "updated_at", "TEXT")
        _ensure_column(conn, "scenes", "character_ids", "TEXT")
        _ensure_column(conn, "scenes", "review_status", "TEXT NOT NULL DEFAULT 'draft'")
        _ensure_column(conn, "scenes", "emotion", "TEXT")
        _ensure_column(conn, "scenes", "keyframe_source", "TEXT")
        _ensure_column(conn, "scenes", "effects_json", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(conn, "scenes", "dialogue_pause_seconds", "REAL NOT NULL DEFAULT 0.25")
        _ensure_column(conn, "scenes", "music_path", "TEXT")
        _ensure_column(conn, "scenes", "music_volume", "REAL")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_scenes_project_num
            ON scenes(project_id, scene_number)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS characters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                name TEXT,
                description TEXT,
                reference_image_path TEXT,
                voice_preset TEXT,
                body_type TEXT,
                height TEXT,
                hair TEXT,
                outfit TEXT,
                art_style TEXT,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        _ensure_column(conn, "characters", "body_type", "TEXT")
        _ensure_column(conn, "characters", "height", "TEXT")
        _ensure_column(conn, "characters", "hair", "TEXT")
        _ensure_column(conn, "characters", "outfit", "TEXT")
        _ensure_column(conn, "characters", "art_style", "TEXT")
        _ensure_column(conn, "characters", "accessories", "TEXT")
        _ensure_column(conn, "characters", "personality", "TEXT")
        _ensure_column(conn, "characters", "voice_rate", "TEXT NOT NULL DEFAULT '+0%'")
        _ensure_column(conn, "characters", "voice_pitch", "TEXT NOT NULL DEFAULT '+0Hz'")
        _ensure_column(conn, "characters", "voice_language", "TEXT NOT NULL DEFAULT 'en-US'")
        _ensure_column(conn, "characters", "voice_provider", "TEXT NOT NULL DEFAULT 'edge_tts'")
        _ensure_column(conn, "characters", "facial_features", "TEXT")
        _ensure_column(conn, "characters", "eye_color", "TEXT")
        _ensure_column(conn, "characters", "character_role", "TEXT")
        _ensure_column(conn, "characters", "consistency_mode", "TEXT NOT NULL DEFAULT 'locked'")
        _ensure_column(conn, "characters", "consistency_instructions", "TEXT")
        _ensure_column(conn, "characters", "created_at", "TEXT")
        _ensure_column(conn, "characters", "updated_at", "TEXT")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sfx_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                scene_number INTEGER NOT NULL,
                shot_id INTEGER,
                file_path TEXT NOT NULL,
                original_filename TEXT,
                category TEXT NOT NULL DEFAULT 'custom',
                label TEXT,
                start_seconds REAL NOT NULL DEFAULT 0.0,
                volume REAL NOT NULL DEFAULT 0.6,
                fade_in_sec REAL NOT NULL DEFAULT 0.0,
                fade_out_sec REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sfx_events_proj_scene
            ON sfx_events(project_id, scene_number)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audio_licenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                file_path TEXT,
                original_filename TEXT,
                media_role TEXT NOT NULL,
                source TEXT,
                creator TEXT,
                license_type TEXT NOT NULL DEFAULT 'unknown',
                usage_restrictions TEXT,
                attribution_text TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_audio_licenses_project
            ON audio_licenses(project_id)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                scene_id INTEGER NOT NULL,
                shot_number INTEGER NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                camera_angle TEXT NOT NULL DEFAULT 'medium shot',
                camera_movement TEXT NOT NULL DEFAULT 'zoom_in',
                duration_seconds REAL NOT NULL DEFAULT 3.0,
                keyframe_path TEXT,
                clip_path TEXT,
                clip_stale INTEGER NOT NULL DEFAULT 0,
                dialogue_text TEXT,
                sfx_path TEXT,
                transition TEXT NOT NULL DEFAULT 'cut',
                updated_at TEXT,
                review_status TEXT NOT NULL DEFAULT 'draft',
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(scene_id) REFERENCES scenes(id) ON DELETE CASCADE
            )
            """
        )
        _ensure_column(conn, "shots", "review_status", "TEXT NOT NULL DEFAULT 'draft'")
        _ensure_column(conn, "shots", "keyframe_source", "TEXT")
        _ensure_column(conn, "shots", "effects_json", "TEXT NOT NULL DEFAULT '{}'")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS image_assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                file_path TEXT NOT NULL,
                original_filename TEXT,
                source_type TEXT NOT NULL DEFAULT 'imported',
                mime_type TEXT,
                width INTEGER,
                height INTEGER,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                label TEXT,
                character_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(character_id) REFERENCES characters(id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_image_assets_project
            ON image_assets(project_id, source_type)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS provider_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                scene_number INTEGER,
                shot_id INTEGER,
                provider TEXT NOT NULL,
                model TEXT,
                duration_seconds REAL NOT NULL DEFAULT 0,
                estimated_cost_usd REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        _ensure_column(conn, "provider_usage", "domain", "TEXT NOT NULL DEFAULT 'video'")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_provider_usage_project
            ON provider_usage(project_id)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS document_pages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                source_filename TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                page_type TEXT NOT NULL DEFAULT 'image',
                image_path TEXT,
                extracted_text TEXT NOT NULL DEFAULT '',
                ocr_regions_json TEXT,
                ocr_provider TEXT,
                reading_order TEXT NOT NULL DEFAULT 'ltr',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_doc_pages_proj_file
            ON document_pages(project_id, source_filename, page_number)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS story_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                source_filename TEXT,
                provider_used TEXT NOT NULL,
                analysis_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS character_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                character_id INTEGER NOT NULL,
                image_path TEXT NOT NULL,
                label TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(character_id) REFERENCES characters(id) ON DELETE CASCADE
            )
            """
        )
        _ensure_column(conn, "character_references", "category", "TEXT NOT NULL DEFAULT 'custom'")
        _ensure_column(conn, "character_references", "description", "TEXT")
        _ensure_column(conn, "character_references", "is_primary", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "character_references", "sort_order", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "character_references", "mime_type", "TEXT")
        _ensure_column(conn, "character_references", "width", "INTEGER")
        _ensure_column(conn, "character_references", "height", "INTEGER")
        _ensure_column(conn, "character_references", "size_bytes", "INTEGER")
        _ensure_column(conn, "character_references", "outfit_id", "INTEGER")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS character_outfits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                character_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT,
                is_default INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(character_id) REFERENCES characters(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_character_outfits_char
            ON character_outfits(project_id, character_id, sort_order, id)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scene_character_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                scene_id INTEGER NOT NULL,
                character_id INTEGER NOT NULL,
                outfit_id INTEGER,
                consistency_override TEXT,
                appearance_override TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(scene_id, character_id),
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(scene_id) REFERENCES scenes(id) ON DELETE CASCADE,
                FOREIGN KEY(character_id) REFERENCES characters(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_scene_char_assign_scene
            ON scene_character_assignments(project_id, scene_id, sort_order, id)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_shots_scene_num
            ON shots(scene_id, shot_number)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                job_type TEXT NOT NULL,
                target_key TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'queued',
                payload_json TEXT NOT NULL DEFAULT '{}',
                progress_current INTEGER NOT NULL DEFAULT 0,
                progress_total INTEGER NOT NULL DEFAULT 1,
                current_step TEXT NOT NULL DEFAULT '',
                result_json TEXT,
                error_message TEXT,
                retry_count INTEGER NOT NULL DEFAULT 0,
                cancel_requested INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_jobs_project_status
            ON jobs(project_id, status)
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_active_unique
            ON jobs(project_id, job_type, target_key)
            WHERE status IN ('queued', 'running')
            """
        )


def upsert_project(
    project_id: str,
    title: str,
    style: str = "anime",
) -> dict[str, Any]:
    """Create a project or update title/style if project_id already exists."""
    now = _now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO projects (project_id, title, style, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(project_id) DO UPDATE SET
                title = excluded.title,
                style = excluded.style,
                updated_at = excluded.updated_at
            """,
            (project_id, title, style, now, now),
        )
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row)


def get_project(project_id: str) -> dict[str, Any] | None:
    """Fetch a single project by ID, or None if not found."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row) if row is not None else None


def list_projects() -> list[dict[str, Any]]:
    """Return all saved projects, most recently created first."""
    with get_connection() as conn:
        rows = conn.execute(
            f"{_PROJECT_SELECT} ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
    return [_normalize_project(row) for row in rows]


def update_project_final_video(
    project_id: str,
    final_video_path: str,
) -> dict[str, Any] | None:
    """Update final_video_path, clear export_stale, and record export_updated_at."""
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE projects
            SET final_video_path = ?,
                export_stale = 0,
                export_updated_at = ?,
                updated_at = ?
            WHERE project_id = ?
            """,
            (final_video_path, now, now, project_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row) if row is not None else None


def count_project_split_impact(project_id: str) -> dict[str, int]:
    """Read-only count of scenes, dependent rows, and generated media wiped on re-split."""
    with get_connection() as conn:
        scene_row = conn.execute(
            """
            SELECT
                COUNT(*) AS scene_count,
                SUM(CASE WHEN clip_path IS NOT NULL AND TRIM(clip_path) != '' THEN 1 ELSE 0 END) AS rendered_clip_count,
                SUM(CASE WHEN audio_path IS NOT NULL AND TRIM(audio_path) != '' THEN 1 ELSE 0 END) AS audio_count,
                SUM(CASE WHEN keyframe_path IS NOT NULL AND TRIM(keyframe_path) != '' THEN 1 ELSE 0 END) AS keyframe_count
            FROM scenes
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchone()
        shot_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM shots WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
        )
        assignment_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM scene_character_assignments WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
        )
    return {
        "scene_count": int(scene_row["scene_count"] or 0),
        "shot_count": shot_count,
        "assignment_count": assignment_count,
        "rendered_clip_count": int(scene_row["rendered_clip_count"] or 0),
        "audio_count": int(scene_row["audio_count"] or 0),
        "keyframe_count": int(scene_row["keyframe_count"] or 0),
    }


def replace_scenes(
    project_id: str,
    scenes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Replace all saved scenes for a project inside one transaction.

    WARNING: Deleting scenes cascades `shots` and `scene_character_assignments`
    linked via `scenes(id) ON DELETE CASCADE`. Callers should warn or preserve
    before re-splitting an already-configured storyboard.
    """
    now = _now_iso()
    with get_connection() as conn:
        conn.execute("DELETE FROM scenes WHERE project_id = ?", (project_id,))
        conn.executemany(
            """
            INSERT INTO scenes (
                project_id,
                scene_number,
                title,
                narration,
                visual_prompt,
                camera_angle,
                duration_seconds,
                keyframe_path,
                clip_path,
                audio_path,
                clip_stale,
                audio_duration_seconds,
                clip_duration_seconds,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    project_id,
                    int(scene["scene_number"]),
                    str(scene["title"]),
                    str(scene["narration"]),
                    str(scene["visual_prompt"]),
                    str(scene["camera_angle"]),
                    int(scene["duration_seconds"]),
                    scene.get("keyframe_path"),
                    scene.get("clip_path"),
                    scene.get("audio_path"),
                    1 if scene.get("clip_stale") else 0,
                    scene.get("audio_duration_seconds"),
                    scene.get("clip_duration_seconds"),
                    now,
                )
                for scene in scenes
            ],
        )
        _mark_project_export_stale(conn, project_id)
        rows = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? ORDER BY scene_number ASC",
            (project_id,),
        ).fetchall()
    return [_normalize_scene(row) for row in rows]


def list_scenes(project_id: str) -> list[dict[str, Any]]:
    """Return all saved scenes for a project ordered by scene_number."""
    with get_connection() as conn:
        rows = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? ORDER BY scene_number ASC",
            (project_id,),
        ).fetchall()
    return [_normalize_scene(row) for row in rows]


def append_scene(
    project_id: str,
    scene: dict[str, Any],
) -> dict[str, Any]:
    """Insert a single scene without removing existing scenes for the project."""
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO scenes (
                project_id,
                scene_number,
                title,
                narration,
                visual_prompt,
                camera_angle,
                duration_seconds,
                keyframe_path,
                keyframe_source,
                effects_json,
                clip_path,
                audio_path,
                clip_stale,
                audio_duration_seconds,
                clip_duration_seconds,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                int(scene["scene_number"]),
                str(scene["title"]),
                str(scene["narration"]),
                str(scene["visual_prompt"]),
                str(scene["camera_angle"]),
                int(scene["duration_seconds"]),
                scene.get("keyframe_path"),
                scene.get("keyframe_source"),
                json.dumps(scene.get("effects") or {}) if not scene.get("effects_json") else str(scene.get("effects_json")),
                scene.get("clip_path"),
                scene.get("audio_path"),
                1 if scene.get("clip_stale") else 0,
                scene.get("audio_duration_seconds"),
                scene.get("clip_duration_seconds"),
                now,
            ),
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return _normalize_scene(row)


def get_scene(project_id: str, scene_number: int) -> dict[str, Any] | None:
    """Fetch a single scene by project_id and scene_number."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def delete_scene(project_id: str, scene_number: int) -> dict[str, Any] | None:
    """Delete a single scene row and return the deleted scene dict, or None."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM scenes WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        )
        _mark_project_export_stale(conn, project_id)
    return _normalize_scene(row)


def update_scene_keyframe(
    project_id: str,
    scene_number: int,
    keyframe_path: str,
    keyframe_source: str | None = None,
) -> dict[str, Any] | None:
    """Update a scene's keyframe_path/source, mark clip/export stale, and return the row."""
    now = _now_iso()
    with get_connection() as conn:
        if keyframe_source is not None:
            cursor = conn.execute(
                """
                UPDATE scenes
                SET keyframe_path = ?,
                    keyframe_source = ?,
                    clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                    updated_at = ?
                WHERE project_id = ? AND scene_number = ?
                """,
                (keyframe_path, keyframe_source, now, project_id, scene_number),
            )
        else:
            cursor = conn.execute(
                """
                UPDATE scenes
                SET keyframe_path = ?,
                    clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                    updated_at = ?
                WHERE project_id = ? AND scene_number = ?
                """,
                (keyframe_path, now, project_id, scene_number),
            )
        if cursor.rowcount == 0:
            return None
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def update_scene_clip(
    project_id: str,
    scene_number: int,
    clip_path: str,
    clip_duration_seconds: float | None = None,
) -> dict[str, Any] | None:
    """Update a scene's clip_path, clear clip_stale, mark export stale, and return the row."""
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE scenes
            SET clip_path = ?,
                clip_stale = 0,
                clip_duration_seconds = ?,
                updated_at = ?
            WHERE project_id = ? AND scene_number = ?
            """,
            (clip_path, clip_duration_seconds, now, project_id, scene_number),
        )
        if cursor.rowcount == 0:
            return None
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def update_scene_audio(
    project_id: str,
    scene_number: int,
    audio_path: str,
    audio_duration_seconds: float | None = None,
) -> dict[str, Any] | None:
    """Update a scene's audio_path, record duration, mark stale if longer than clip."""
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
        if existing is None:
            return None

        clip_stale = int(existing["clip_stale"] or 0)
        has_clip = bool((existing["clip_path"] or "").strip())
        if has_clip and audio_duration_seconds is not None:
            clip_dur = existing["clip_duration_seconds"]
            baseline_dur = (
                float(clip_dur)
                if clip_dur is not None
                else float(existing["duration_seconds"] or 0)
            )
            if audio_duration_seconds > baseline_dur + 0.05:
                clip_stale = 1

        conn.execute(
            """
            UPDATE scenes
            SET audio_path = ?,
                audio_duration_seconds = ?,
                clip_stale = ?,
                updated_at = ?
            WHERE project_id = ? AND scene_number = ?
            """,
            (
                audio_path,
                audio_duration_seconds,
                clip_stale,
                now,
                project_id,
                scene_number,
            ),
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


VALID_CONSISTENCY_MODES = ("locked", "unlocked", "custom")
VALID_REFERENCE_CATEGORIES = (
    "face",
    "full_body",
    "front",
    "side",
    "back",
    "expressions",
    "outfit",
    "custom",
)

_CHARACTER_SELECT = """
    SELECT
        id,
        project_id,
        name,
        description,
        reference_image_path,
        voice_preset,
        voice_rate,
        voice_pitch,
        voice_language,
        voice_provider,
        body_type,
        height,
        hair,
        outfit,
        art_style,
        accessories,
        personality,
        facial_features,
        eye_color,
        character_role,
        consistency_mode,
        consistency_instructions,
        created_at,
        updated_at
    FROM characters
"""

_CHARACTER_UPDATABLE_FIELDS = {
    "name",
    "description",
    "reference_image_path",
    "voice_preset",
    "voice_rate",
    "voice_pitch",
    "voice_language",
    "voice_provider",
    "body_type",
    "height",
    "hair",
    "outfit",
    "art_style",
    "accessories",
    "personality",
    "facial_features",
    "eye_color",
    "character_role",
    "consistency_mode",
    "consistency_instructions",
    "updated_at",
}


def add_character(
    project_id: str,
    name: str,
    description: str,
    reference_image_path: str | None = None,
    voice_preset: str | None = None,
    voice_rate: str = "+0%",
    voice_pitch: str = "+0Hz",
    voice_language: str = "en-US",
    voice_provider: str = "edge_tts",
    body_type: str | None = None,
    height: str | None = None,
    hair: str | None = None,
    outfit: str | None = None,
    art_style: str | None = None,
    accessories: str | None = None,
    personality: str | None = None,
    facial_features: str | None = None,
    eye_color: str | None = None,
    character_role: str | None = None,
    consistency_mode: str = "locked",
    consistency_instructions: str | None = None,
) -> dict[str, Any]:
    """Insert a character sheet record for a project."""
    now = _now_iso()
    mode = (consistency_mode or "locked").strip().lower()
    if mode not in VALID_CONSISTENCY_MODES:
        mode = "locked"
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO characters (
                project_id,
                name,
                description,
                reference_image_path,
                voice_preset,
                voice_rate,
                voice_pitch,
                voice_language,
                voice_provider,
                body_type,
                height,
                hair,
                outfit,
                art_style,
                accessories,
                personality,
                facial_features,
                eye_color,
                character_role,
                consistency_mode,
                consistency_instructions,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                name,
                description,
                reference_image_path,
                voice_preset,
                voice_rate or "+0%",
                voice_pitch or "+0Hz",
                voice_language or "en-US",
                voice_provider or "edge_tts",
                body_type,
                height,
                hair,
                outfit,
                art_style,
                accessories,
                personality,
                facial_features,
                eye_color,
                character_role,
                mode,
                consistency_instructions,
                now,
                now,
            ),
        )
        row = conn.execute(
            f"{_CHARACTER_SELECT} WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def get_character(project_id: str, character_id: int) -> dict[str, Any] | None:
    """Fetch a single character by project_id and character_id."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_CHARACTER_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, character_id),
        ).fetchone()
    return dict(row) if row is not None else None


def update_character(
    project_id: str,
    character_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    """Update allowed fields on a character belonging to project_id."""
    updates = {
        key: value
        for key, value in fields.items()
        if key in _CHARACTER_UPDATABLE_FIELDS
    }
    if not updates:
        return get_character(project_id, character_id)

    updates["updated_at"] = _now_iso()
    assignments = ", ".join(f"{col} = ?" for col in updates.keys())
    params = list(updates.values()) + [project_id, character_id]

    with get_connection() as conn:
        existing = conn.execute(
            f"{_CHARACTER_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, character_id),
        ).fetchone()
        if existing is None:
            return None

        voice_changed = False
        for vf in ("voice_preset", "voice_rate", "voice_pitch", "voice_language", "voice_provider"):
            if vf in updates:
                old_val = str(existing[vf] or "").strip()
                new_val = str(updates[vf] or "").strip()
                if old_val != new_val:
                    voice_changed = True
                    break

        conn.execute(
            f"UPDATE characters SET {assignments} WHERE project_id = ? AND id = ?",
            params,
        )
        if voice_changed:
            _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            f"{_CHARACTER_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, character_id),
        ).fetchone()
    return dict(row) if row is not None else None


def list_characters(project_id: str) -> list[dict[str, Any]]:
    """Return all saved characters for a project ordered by creation order."""
    with get_connection() as conn:
        rows = conn.execute(
            f"{_CHARACTER_SELECT} WHERE project_id = ? ORDER BY id ASC",
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_character(project_id: str, character_id: int) -> bool:
    """Delete a character belonging to project_id and scrub its ID from scenes.character_ids."""
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM characters WHERE project_id = ? AND id = ?",
            (project_id, character_id),
        )
        if cursor.rowcount <= 0:
            return False
        scene_rows = conn.execute(
            "SELECT id, character_ids FROM scenes WHERE project_id = ? AND character_ids IS NOT NULL",
            (project_id,),
        ).fetchall()
        for srow in scene_rows:
            raw = srow["character_ids"]
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if isinstance(parsed, list) and character_id in [
                int(x) for x in parsed if str(x).isdigit()
            ]:
                cleaned = [int(x) for x in parsed if str(x).isdigit() and int(x) != character_id]
                conn.execute(
                    "UPDATE scenes SET character_ids = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(cleaned), now, int(srow["id"])),
                )
        return True


# ---------------------------------------------------------------------------
# Project Music Helpers (Task B1)
# ---------------------------------------------------------------------------


def update_project_music(
    project_id: str,
    music_path: str | None,
    music_volume: float | None = None,
) -> dict[str, Any] | None:
    """Update or clear a project's background music path/volume and mark export stale."""
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if existing is None:
            return None
        new_volume = (
            max(0.0, min(1.0, float(music_volume)))
            if music_volume is not None
            else float(existing["music_volume"] if existing["music_volume"] is not None else 0.15)
        )
        conn.execute(
            """
            UPDATE projects
            SET music_path = ?,
                music_volume = ?,
                export_stale = 1,
                updated_at = ?
            WHERE project_id = ?
            """,
            (music_path, new_volume, now, project_id),
        )
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row) if row is not None else None


# ---------------------------------------------------------------------------
# Scene Management Helpers (Task B2)
# ---------------------------------------------------------------------------

_SCENE_UPDATABLE_FIELDS = {
    "title",
    "narration",
    "visual_prompt",
    "camera_angle",
    "duration_seconds",
    "character_ids",
    "review_status",
    "emotion",
    "effects",
    "effects_json",
    "keyframe_source",
    "dialogue_pause_seconds",
    "music_path",
    "music_volume",
}


def update_scene(
    project_id: str,
    scene_number: int,
    **fields: Any,
) -> dict[str, Any] | None:
    """Partially update scene metadata and mark export/clip stale appropriately."""
    updates = {k: v for k, v in fields.items() if k in _SCENE_UPDATABLE_FIELDS}
    if not updates:
        return get_scene(project_id, scene_number)

    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
        if existing is None:
            return None

        db_updates: dict[str, Any] = {}
        invalidates_clip = False
        for key, value in updates.items():
            if key == "character_ids":
                serialized = _serialize_character_ids(value)
                if serialized != existing["character_ids"]:
                    invalidates_clip = True
                db_updates[key] = serialized
            elif key == "duration_seconds":
                dur = max(1, min(60, int(value)))
                if dur != int(existing["duration_seconds"] or 0):
                    invalidates_clip = True
                db_updates[key] = dur
            elif key == "effects":
                db_updates["effects_json"] = json.dumps(value or {})
                invalidates_clip = True
            elif key in {"narration", "visual_prompt", "camera_angle", "effects_json"}:
                text_val = str(value)
                if text_val != str(existing[key] or ""):
                    invalidates_clip = True
                db_updates[key] = text_val
            else:
                db_updates[key] = str(value)

        has_clip = bool((existing["clip_path"] or "").strip())
        if invalidates_clip and has_clip:
            db_updates["clip_stale"] = 1
        db_updates["updated_at"] = now

        assignments = ", ".join(f"{col} = ?" for col in db_updates.keys())
        params = list(db_updates.values()) + [project_id, scene_number]
        conn.execute(
            f"UPDATE scenes SET {assignments} WHERE project_id = ? AND scene_number = ?",
            params,
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def get_scene_by_id(project_id: str, scene_id: int) -> dict[str, Any] | None:
    """Fetch a single scene by project_id and immutable scene id."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, scene_id),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def apply_scene_reorder(
    project_id: str,
    ordered_updates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Persist reordered scene_number values and updated media paths in one transaction."""
    now = _now_iso()
    with get_connection() as conn:
        for item in ordered_updates:
            conn.execute(
                """
                UPDATE scenes
                SET scene_number = ?,
                    keyframe_path = ?,
                    clip_path = ?,
                    audio_path = ?,
                    updated_at = ?
                WHERE project_id = ? AND id = ?
                """,
                (
                    int(item["new_scene_number"]),
                    item.get("keyframe_path"),
                    item.get("clip_path"),
                    item.get("audio_path"),
                    now,
                    project_id,
                    int(item["id"]),
                ),
            )
        _mark_project_export_stale(conn, project_id)
        rows = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? ORDER BY scene_number ASC",
            (project_id,),
        ).fetchall()
    return [_normalize_scene(row) for row in rows]


# ---------------------------------------------------------------------------
# Shot Management Helpers (Task B3)
# ---------------------------------------------------------------------------

_SHOT_UPDATABLE_FIELDS = {
    "description",
    "camera_angle",
    "camera_movement",
    "duration_seconds",
    "dialogue_text",
    "transition",
    "sfx_path",
    "review_status",
    "effects",
    "effects_json",
    "keyframe_source",
}


def _mark_parent_scene_stale_for_shot(conn: sqlite3.Connection, scene_id: int, project_id: str) -> None:
    conn.execute(
        """
        UPDATE scenes
        SET clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
            updated_at = ?
        WHERE id = ? AND project_id = ?
        """,
        (_now_iso(), scene_id, project_id),
    )
    _mark_project_export_stale(conn, project_id)


def add_shot(
    project_id: str,
    scene_id: int,
    description: str = "",
    camera_angle: str = "medium shot",
    camera_movement: str = "zoom_in",
    duration_seconds: float = 3.0,
    dialogue_text: str | None = None,
    transition: str = "cut",
    keyframe_path: str | None = None,
    keyframe_source: str | None = None,
    effects: dict[str, Any] | None = None,
    sfx_path: str | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        max_row = conn.execute(
            "SELECT COALESCE(MAX(shot_number), 0) AS m FROM shots WHERE scene_id = ?",
            (scene_id,),
        ).fetchone()
        next_num = int(max_row["m"] or 0) + 1
        cursor = conn.execute(
            """
            INSERT INTO shots (
                project_id, scene_id, shot_number, description, camera_angle,
                camera_movement, duration_seconds, keyframe_path, keyframe_source,
                effects_json, clip_path, clip_stale, dialogue_text, sfx_path,
                transition, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?, ?)
            """,
            (
                project_id,
                scene_id,
                next_num,
                description,
                camera_angle,
                camera_movement,
                max(0.5, min(60.0, float(duration_seconds))),
                keyframe_path,
                keyframe_source,
                json.dumps(effects or {}),
                dialogue_text,
                sfx_path,
                transition,
                now,
            ),
        )
        _mark_parent_scene_stale_for_shot(conn, scene_id, project_id)
        row = conn.execute(f"{_SHOT_SELECT} WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _normalize_shot(row)


def list_shots(scene_id: int) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_SHOT_SELECT} WHERE scene_id = ? ORDER BY shot_number ASC, id ASC",
            (scene_id,),
        ).fetchall()
    return [_normalize_shot(row) for row in rows]


def list_project_shots(project_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? ORDER BY scene_id ASC, shot_number ASC",
            (project_id,),
        ).fetchall()
    return [_normalize_shot(row) for row in rows]


def get_shot(project_id: str, shot_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
    return _normalize_shot(row) if row is not None else None


def update_shot(project_id: str, shot_id: int, **fields: Any) -> dict[str, Any] | None:
    updates = {k: v for k, v in fields.items() if k in _SHOT_UPDATABLE_FIELDS}
    if not updates:
        return get_shot(project_id, shot_id)

    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
        if existing is None:
            return None

        db_updates: dict[str, Any] = {}
        for key, value in updates.items():
            if key == "duration_seconds":
                db_updates[key] = max(0.5, min(60.0, float(value)))
            elif key == "effects":
                db_updates["effects_json"] = json.dumps(value or {})
            else:
                db_updates[key] = value
        if (existing["clip_path"] or "").strip():
            db_updates["clip_stale"] = 1
        db_updates["updated_at"] = now

        assignments = ", ".join(f"{col} = ?" for col in db_updates.keys())
        params = list(db_updates.values()) + [project_id, shot_id]
        conn.execute(
            f"UPDATE shots SET {assignments} WHERE project_id = ? AND id = ?",
            params,
        )
        _mark_parent_scene_stale_for_shot(conn, int(existing["scene_id"]), project_id)
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
    return _normalize_shot(row) if row is not None else None


def update_shot_keyframe(
    project_id: str,
    shot_id: int,
    keyframe_path: str,
    keyframe_source: str | None = None,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
        if existing is None:
            return None
        if keyframe_source is not None:
            conn.execute(
                """
                UPDATE shots
                SET keyframe_path = ?,
                    keyframe_source = ?,
                    clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                    updated_at = ?
                WHERE project_id = ? AND id = ?
                """,
                (keyframe_path, keyframe_source, now, project_id, shot_id),
            )
        else:
            conn.execute(
                """
                UPDATE shots
                SET keyframe_path = ?,
                    clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                    updated_at = ?
                WHERE project_id = ? AND id = ?
                """,
                (keyframe_path, now, project_id, shot_id),
            )
        _mark_parent_scene_stale_for_shot(conn, int(existing["scene_id"]), project_id)
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
    return _normalize_shot(row) if row is not None else None


def update_shot_sfx(
    project_id: str,
    shot_id: int,
    sfx_path: str | None,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            """
            UPDATE shots
            SET sfx_path = ?,
                clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                updated_at = ?
            WHERE project_id = ? AND id = ?
            """,
            (sfx_path, now, project_id, shot_id),
        )
        _mark_parent_scene_stale_for_shot(conn, int(existing["scene_id"]), project_id)
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
    return _normalize_shot(row) if row is not None else None


def update_shot_clip(
    project_id: str,
    shot_id: int,
    clip_path: str,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            """
            UPDATE shots
            SET clip_path = ?,
                clip_stale = 0,
                updated_at = ?
            WHERE project_id = ? AND id = ?
            """,
            (clip_path, now, project_id, shot_id),
        )
        _mark_parent_scene_stale_for_shot(conn, int(existing["scene_id"]), project_id)
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
    return _normalize_shot(row) if row is not None else None


def delete_shot(project_id: str, shot_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM shots WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        )
        _mark_parent_scene_stale_for_shot(conn, int(row["scene_id"]), project_id)
    return _normalize_shot(row)


def reorder_shots(
    project_id: str,
    scene_id: int,
    shot_ids: list[int],
) -> list[dict[str, Any]]:
    now = _now_iso()
    with get_connection() as conn:
        for new_num, shot_id in enumerate(shot_ids, start=1):
            conn.execute(
                """
                UPDATE shots
                SET shot_number = ?, updated_at = ?
                WHERE project_id = ? AND scene_id = ? AND id = ?
                """,
                (new_num, now, project_id, scene_id, int(shot_id)),
            )
        _mark_parent_scene_stale_for_shot(conn, scene_id, project_id)
        rows = conn.execute(
            f"{_SHOT_SELECT} WHERE scene_id = ? ORDER BY shot_number ASC, id ASC",
            (scene_id,),
        ).fetchall()
    return [_normalize_shot(row) for row in rows]


# ---------------------------------------------------------------------------
# Persistent Job Queue Helpers (Task B5)
# ---------------------------------------------------------------------------


def create_job(
    job_id: str,
    project_id: str,
    job_type: str,
    target_key: str = "",
    payload: dict[str, Any] | None = None,
    progress_total: int = 1,
) -> dict[str, Any]:
    """Insert a queued job atomically, rejecting active duplicates via DuplicateJobError."""
    now = _now_iso()
    safe_payload = json.dumps(payload or {})
    conn = sqlite3.connect(DB_PATH, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("BEGIN IMMEDIATE;")
        existing = conn.execute(
            f"{_JOB_SELECT} WHERE project_id = ? AND job_type = ? AND target_key = ? "
            "AND status IN ('queued', 'running')",
            (project_id, job_type, target_key),
        ).fetchone()
        if existing is not None:
            conn.execute("ROLLBACK;")
            raise DuplicateJobError(_normalize_job(existing))

        conn.execute(
            """
            INSERT INTO jobs (
                job_id, project_id, job_type, target_key, status, payload_json,
                progress_current, progress_total, current_step, retry_count,
                cancel_requested, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'queued', ?, 0, ?, 'Queued', 0, 0, ?, ?)
            """,
            (
                job_id,
                project_id,
                job_type,
                target_key,
                safe_payload,
                max(1, int(progress_total)),
                now,
                now,
            ),
        )
        row = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
        conn.execute("COMMIT;")
        return _normalize_job(row)
    except DuplicateJobError:
        raise
    except sqlite3.IntegrityError:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        existing = conn.execute(
            f"{_JOB_SELECT} WHERE project_id = ? AND job_type = ? AND target_key = ? "
            "AND status IN ('queued', 'running')",
            (project_id, job_type, target_key),
        ).fetchone()
        if existing is not None:
            raise DuplicateJobError(_normalize_job(existing))
        raise
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def get_job(job_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
    return _normalize_job(row) if row is not None else None


def list_jobs(project_id: str, status: str | None = None) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if status:
            rows = conn.execute(
                f"{_JOB_SELECT} WHERE project_id = ? AND status = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 100",
                (project_id, status),
            ).fetchall()
        else:
            rows = conn.execute(
                f"{_JOB_SELECT} WHERE project_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 100",
                (project_id,),
            ).fetchall()
    return [_normalize_job(row) for row in rows]


def claim_next_job() -> dict[str, Any] | None:
    """Atomically claim the oldest queued job and transition it to running."""
    now = _now_iso()
    conn = sqlite3.connect(DB_PATH, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("BEGIN IMMEDIATE;")
        row = conn.execute(
            f"{_JOB_SELECT} WHERE status = 'queued' ORDER BY created_at ASC, rowid ASC LIMIT 1"
        ).fetchone()
        if row is None:
            conn.execute("COMMIT;")
            return None
        conn.execute(
            """
            UPDATE jobs
            SET status = 'running',
                started_at = ?,
                current_step = 'Starting',
                updated_at = ?
            WHERE job_id = ?
            """,
            (now, now, row["job_id"]),
        )
        claimed = conn.execute(
            f"{_JOB_SELECT} WHERE job_id = ?",
            (row["job_id"],),
        ).fetchone()
        conn.execute("COMMIT;")
        return _normalize_job(claimed)
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def update_job_progress(
    job_id: str,
    progress_current: int,
    progress_total: int,
    current_step: str,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE jobs
            SET progress_current = ?,
                progress_total = ?,
                current_step = ?,
                updated_at = ?
            WHERE job_id = ?
            """,
            (int(progress_current), max(1, int(progress_total)), current_step, now, job_id),
        )
        row = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
    return _normalize_job(row) if row is not None else None


def finish_job(
    job_id: str,
    status: str,
    result: dict[str, Any] | None = None,
    error_message: str | None = None,
    current_step: str | None = None,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
        if existing is None:
            return None
        step = current_step if current_step is not None else status.capitalize()
        progress_cur = (
            int(existing["progress_total"])
            if status == "succeeded"
            else int(existing["progress_current"])
        )
        conn.execute(
            """
            UPDATE jobs
            SET status = ?,
                progress_current = ?,
                current_step = ?,
                result_json = ?,
                error_message = ?,
                finished_at = ?,
                updated_at = ?
            WHERE job_id = ?
            """,
            (
                status,
                progress_cur,
                step,
                json.dumps(result) if result is not None else None,
                error_message,
                now,
                now,
                job_id,
            ),
        )
        row = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
    return _normalize_job(row) if row is not None else None


def request_cancel_job(job_id: str) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
        if existing is None:
            return None
        if existing["status"] == "queued":
            conn.execute(
                """
                UPDATE jobs
                SET status = 'cancelled',
                    cancel_requested = 1,
                    current_step = 'Cancelled before start',
                    finished_at = ?,
                    updated_at = ?
                WHERE job_id = ?
                """,
                (now, now, job_id),
            )
        elif existing["status"] == "running":
            conn.execute(
                """
                UPDATE jobs
                SET cancel_requested = 1,
                    current_step = 'Cancelling...',
                    updated_at = ?
                WHERE job_id = ?
                """,
                (now, job_id),
            )
        row = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
    return _normalize_job(row) if row is not None else None


def is_job_cancel_requested(job_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT cancel_requested FROM jobs WHERE job_id = ?",
            (job_id,),
        ).fetchone()
    return bool(row and row["cancel_requested"])


def retry_job(job_id: str) -> dict[str, Any] | None:
    """Re-queue a failed/cancelled/interrupted job incrementing retry_count."""
    now = _now_iso()
    conn = sqlite3.connect(DB_PATH, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("BEGIN IMMEDIATE;")
        existing = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
        if existing is None:
            conn.execute("COMMIT;")
            return None
        if existing["status"] not in {"failed", "cancelled", "interrupted"}:
            conn.execute("COMMIT;")
            return _normalize_job(existing)

        dup = conn.execute(
            f"{_JOB_SELECT} WHERE project_id = ? AND job_type = ? AND target_key = ? "
            "AND status IN ('queued', 'running') AND job_id != ?",
            (existing["project_id"], existing["job_type"], existing["target_key"], job_id),
        ).fetchone()
        if dup is not None:
            conn.execute("ROLLBACK;")
            raise DuplicateJobError(_normalize_job(dup))

        conn.execute(
            """
            UPDATE jobs
            SET status = 'queued',
                progress_current = 0,
                current_step = 'Queued for retry',
                error_message = NULL,
                result_json = NULL,
                cancel_requested = 0,
                retry_count = retry_count + 1,
                started_at = NULL,
                finished_at = NULL,
                updated_at = ?
            WHERE job_id = ?
            """,
            (now, job_id),
        )
        row = conn.execute(f"{_JOB_SELECT} WHERE job_id = ?", (job_id,)).fetchone()
        conn.execute("COMMIT;")
        return _normalize_job(row)
    except DuplicateJobError:
        raise
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def recover_interrupted_jobs() -> int:
    """Mark any jobs left in 'running' status after a crash/restart as 'interrupted'."""
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE jobs
            SET status = 'interrupted',
                current_step = 'Interrupted by restart',
                error_message = 'Backend restarted while job was running. Click Retry to resume.',
                finished_at = ?,
                updated_at = ?
            WHERE status = 'running'
            """,
            (now, now),
        )
        return cursor.rowcount


# ---------------------------------------------------------------------------
# Milestone C Helpers — Document Pages, OCR, Story Analyses, Multi-Ref Images
# ---------------------------------------------------------------------------

_DOC_PAGE_SELECT = """
    SELECT
        id,
        project_id,
        source_filename,
        page_number,
        page_type,
        image_path,
        extracted_text,
        ocr_regions_json,
        ocr_provider,
        reading_order,
        created_at,
        updated_at
    FROM document_pages
"""


def _normalize_doc_page(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_regions = data.get("ocr_regions_json")
    try:
        data["ocr_regions"] = json.loads(raw_regions) if raw_regions else []
    except (ValueError, TypeError):
        data["ocr_regions"] = []
    return data


def replace_document_pages(
    project_id: str,
    source_filename: str,
    pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    now = _now_iso()
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM document_pages WHERE project_id = ? AND source_filename = ?",
            (project_id, source_filename),
        )
        for p in pages:
            regions = p.get("ocr_regions")
            conn.execute(
                """
                INSERT INTO document_pages (
                    project_id, source_filename, page_number, page_type,
                    image_path, extracted_text, ocr_regions_json, ocr_provider,
                    reading_order, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    source_filename,
                    int(p["page_number"]),
                    str(p.get("page_type") or "image"),
                    p.get("image_path"),
                    str(p.get("extracted_text") or ""),
                    json.dumps(regions) if regions is not None else None,
                    p.get("ocr_provider"),
                    str(p.get("reading_order") or "ltr"),
                    now,
                    now,
                ),
            )
        rows = conn.execute(
            f"{_DOC_PAGE_SELECT} WHERE project_id = ? AND source_filename = ? ORDER BY page_number ASC",
            (project_id, source_filename),
        ).fetchall()
    return [_normalize_doc_page(r) for r in rows]


def add_document_page(
    project_id: str,
    source_filename: str,
    page_number: int,
    page_type: str = "image",
    image_path: str | None = None,
    extracted_text: str = "",
    reading_order: str = "ltr",
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO document_pages (
                project_id, source_filename, page_number, page_type,
                image_path, extracted_text, ocr_regions_json, ocr_provider,
                reading_order, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)
            """,
            (
                project_id,
                source_filename,
                int(page_number),
                page_type,
                image_path,
                extracted_text,
                reading_order,
                now,
                now,
            ),
        )
        row = conn.execute(
            f"{_DOC_PAGE_SELECT} WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return _normalize_doc_page(row)


def list_document_pages(
    project_id: str,
    source_filename: str | None = None,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if source_filename:
            rows = conn.execute(
                f"{_DOC_PAGE_SELECT} WHERE project_id = ? AND source_filename = ? ORDER BY page_number ASC",
                (project_id, source_filename),
            ).fetchall()
        else:
            rows = conn.execute(
                f"{_DOC_PAGE_SELECT} WHERE project_id = ? ORDER BY source_filename ASC, page_number ASC",
                (project_id,),
            ).fetchall()
    return [_normalize_doc_page(r) for r in rows]


def get_document_page(project_id: str, page_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_DOC_PAGE_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, page_id),
        ).fetchone()
    return _normalize_doc_page(row) if row is not None else None


def update_document_page(
    project_id: str,
    page_id: int,
    *,
    extracted_text: str | None = None,
    ocr_regions: list[dict[str, Any]] | None = None,
    ocr_provider: str | None = None,
    reading_order: str | None = None,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_DOC_PAGE_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, page_id),
        ).fetchone()
        if existing is None:
            return None
        new_text = existing["extracted_text"] if extracted_text is None else extracted_text
        new_regions = (
            existing["ocr_regions_json"]
            if ocr_regions is None
            else json.dumps(ocr_regions)
        )
        new_provider = existing["ocr_provider"] if ocr_provider is None else ocr_provider
        new_order = existing["reading_order"] if reading_order is None else reading_order
        conn.execute(
            """
            UPDATE document_pages
            SET extracted_text = ?,
                ocr_regions_json = ?,
                ocr_provider = ?,
                reading_order = ?,
                updated_at = ?
            WHERE project_id = ? AND id = ?
            """,
            (new_text, new_regions, new_provider, new_order, now, project_id, page_id),
        )
        row = conn.execute(
            f"{_DOC_PAGE_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, page_id),
        ).fetchone()
    return _normalize_doc_page(row) if row is not None else None


def save_story_analysis(
    project_id: str,
    source_filename: str | None,
    provider_used: str,
    analysis: dict[str, Any],
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO story_analyses (
                project_id, source_filename, provider_used, analysis_json, created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (project_id, source_filename, provider_used, json.dumps(analysis), now),
        )
        row = conn.execute(
            "SELECT id, project_id, source_filename, provider_used, analysis_json, created_at "
            "FROM story_analyses WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    data = dict(row)
    data["analysis"] = json.loads(data["analysis_json"])
    return data


def get_latest_story_analysis(project_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, project_id, source_filename, provider_used, analysis_json, created_at "
            "FROM story_analyses WHERE project_id = ? ORDER BY id DESC LIMIT 1",
            (project_id,),
        ).fetchone()
    if row is None:
        return None
    data = dict(row)
    try:
        data["analysis"] = json.loads(data["analysis_json"])
    except (ValueError, TypeError):
        data["analysis"] = {}
    return data


_CHARACTER_REF_SELECT = """
    SELECT
        id,
        project_id,
        character_id,
        image_path,
        label,
        category,
        description,
        is_primary,
        sort_order,
        mime_type,
        width,
        height,
        size_bytes,
        outfit_id,
        created_at
    FROM character_references
"""


def _normalize_character_ref(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["is_primary"] = bool(data.get("is_primary"))
    return data


def add_character_reference(
    project_id: str,
    character_id: int,
    image_path: str,
    label: str | None = None,
    *,
    category: str = "custom",
    description: str | None = None,
    is_primary: bool = False,
    sort_order: int | None = None,
    mime_type: str | None = None,
    width: int | None = None,
    height: int | None = None,
    size_bytes: int | None = None,
    outfit_id: int | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    cat = (category or "custom").strip().lower()
    if cat not in VALID_REFERENCE_CATEGORIES:
        cat = "custom"
    with get_connection() as conn:
        if is_primary:
            conn.execute(
                "UPDATE character_references SET is_primary = 0 WHERE project_id = ? AND character_id = ?",
                (project_id, character_id),
            )
        if sort_order is None:
            max_row = conn.execute(
                "SELECT COALESCE(MAX(sort_order), -1) FROM character_references WHERE project_id = ? AND character_id = ?",
                (project_id, character_id),
            ).fetchone()
            next_order = int(max_row[0]) + 1 if max_row else 0
        else:
            next_order = int(sort_order)
        cursor = conn.execute(
            """
            INSERT INTO character_references (
                project_id, character_id, image_path, label,
                category, description, is_primary, sort_order,
                mime_type, width, height, size_bytes, outfit_id, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                character_id,
                image_path,
                label,
                cat,
                description,
                1 if is_primary else 0,
                next_order,
                mime_type,
                width,
                height,
                size_bytes,
                outfit_id,
                now,
            ),
        )
        row = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return _normalize_character_ref(row)


def get_character_reference(
    project_id: str,
    character_id: int,
    ref_id: int,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, ref_id),
        ).fetchone()
    return _normalize_character_ref(row) if row is not None else None


def list_character_references(
    project_id: str,
    character_id: int,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE project_id = ? AND character_id = ? "
            "ORDER BY sort_order ASC, id ASC",
            (project_id, character_id),
        ).fetchall()
    return [_normalize_character_ref(r) for r in rows]


_CHARACTER_REF_UPDATABLE_FIELDS = {
    "label",
    "category",
    "description",
    "is_primary",
    "sort_order",
    "image_path",
    "mime_type",
    "width",
    "height",
    "size_bytes",
    "outfit_id",
}


def update_character_reference(
    project_id: str,
    character_id: int,
    ref_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    updates = {
        key: value
        for key, value in fields.items()
        if key in _CHARACTER_REF_UPDATABLE_FIELDS
    }
    if not updates:
        return get_character_reference(project_id, character_id, ref_id)
    if "is_primary" in updates:
        updates["is_primary"] = 1 if updates["is_primary"] else 0

    with get_connection() as conn:
        existing = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, ref_id),
        ).fetchone()
        if existing is None:
            return None
        if updates.get("is_primary") == 1:
            conn.execute(
                "UPDATE character_references SET is_primary = 0 WHERE project_id = ? AND character_id = ?",
                (project_id, character_id),
            )
        assignments = ", ".join(f"{col} = ?" for col in updates.keys())
        params = list(updates.values()) + [project_id, character_id, ref_id]
        conn.execute(
            f"UPDATE character_references SET {assignments} WHERE project_id = ? AND character_id = ? AND id = ?",
            params,
        )
        row = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, ref_id),
        ).fetchone()
    return _normalize_character_ref(row) if row is not None else None


def reorder_character_references(
    project_id: str,
    character_id: int,
    ordered_ref_ids: list[int],
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        for order_idx, ref_id in enumerate(ordered_ref_ids):
            conn.execute(
                "UPDATE character_references SET sort_order = ? "
                "WHERE project_id = ? AND character_id = ? AND id = ?",
                (order_idx, project_id, character_id, int(ref_id)),
            )
        rows = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE project_id = ? AND character_id = ? "
            "ORDER BY sort_order ASC, id ASC",
            (project_id, character_id),
        ).fetchall()
    return [_normalize_character_ref(r) for r in rows]


def delete_character_reference(
    project_id: str,
    character_id: int,
    ref_id: int,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_CHARACTER_REF_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, ref_id),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM character_references WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, ref_id),
        )
    return _normalize_character_ref(row)


_CHARACTER_OUTFIT_SELECT = """
    SELECT
        id,
        project_id,
        character_id,
        name,
        description,
        is_default,
        sort_order,
        created_at,
        updated_at
    FROM character_outfits
"""


def _normalize_character_outfit(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["is_default"] = bool(data.get("is_default"))
    return data


def add_character_outfit(
    project_id: str,
    character_id: int,
    name: str,
    description: str | None = None,
    *,
    is_default: bool = False,
    sort_order: int | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        if is_default:
            conn.execute(
                "UPDATE character_outfits SET is_default = 0, updated_at = ? "
                "WHERE project_id = ? AND character_id = ?",
                (now, project_id, character_id),
            )
        if sort_order is None:
            max_row = conn.execute(
                "SELECT COALESCE(MAX(sort_order), -1) FROM character_outfits "
                "WHERE project_id = ? AND character_id = ?",
                (project_id, character_id),
            ).fetchone()
            next_order = int(max_row[0]) + 1 if max_row else 0
        else:
            next_order = int(sort_order)
        cursor = conn.execute(
            """
            INSERT INTO character_outfits (
                project_id, character_id, name, description,
                is_default, sort_order, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                character_id,
                name,
                description,
                1 if is_default else 0,
                next_order,
                now,
                now,
            ),
        )
        row = conn.execute(
            f"{_CHARACTER_OUTFIT_SELECT} WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return _normalize_character_outfit(row)


def get_character_outfit(
    project_id: str,
    character_id: int,
    outfit_id: int,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_CHARACTER_OUTFIT_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, outfit_id),
        ).fetchone()
    return _normalize_character_outfit(row) if row is not None else None


def list_character_outfits(
    project_id: str,
    character_id: int,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_CHARACTER_OUTFIT_SELECT} WHERE project_id = ? AND character_id = ? "
            "ORDER BY sort_order ASC, id ASC",
            (project_id, character_id),
        ).fetchall()
    return [_normalize_character_outfit(r) for r in rows]


_CHARACTER_OUTFIT_UPDATABLE_FIELDS = {
    "name",
    "description",
    "is_default",
    "sort_order",
    "updated_at",
}


def update_character_outfit(
    project_id: str,
    character_id: int,
    outfit_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    updates = {
        key: value
        for key, value in fields.items()
        if key in _CHARACTER_OUTFIT_UPDATABLE_FIELDS
    }
    if not updates:
        return get_character_outfit(project_id, character_id, outfit_id)
    now = _now_iso()
    if "is_default" in updates:
        updates["is_default"] = 1 if updates["is_default"] else 0
    updates["updated_at"] = now

    with get_connection() as conn:
        existing = conn.execute(
            f"{_CHARACTER_OUTFIT_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, outfit_id),
        ).fetchone()
        if existing is None:
            return None
        if updates.get("is_default") == 1:
            conn.execute(
                "UPDATE character_outfits SET is_default = 0, updated_at = ? "
                "WHERE project_id = ? AND character_id = ?",
                (now, project_id, character_id),
            )
        assignments = ", ".join(f"{col} = ?" for col in updates.keys())
        params = list(updates.values()) + [project_id, character_id, outfit_id]
        conn.execute(
            f"UPDATE character_outfits SET {assignments} "
            "WHERE project_id = ? AND character_id = ? AND id = ?",
            params,
        )
        row = conn.execute(
            f"{_CHARACTER_OUTFIT_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, outfit_id),
        ).fetchone()
    return _normalize_character_outfit(row) if row is not None else None


def delete_character_outfit(
    project_id: str,
    character_id: int,
    outfit_id: int,
) -> dict[str, Any] | None:
    """Delete an outfit while detaching (not deleting) any linked character references."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_CHARACTER_OUTFIT_SELECT} WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, outfit_id),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE character_references SET outfit_id = NULL "
            "WHERE project_id = ? AND character_id = ? AND outfit_id = ?",
            (project_id, character_id, outfit_id),
        )
        conn.execute(
            "UPDATE scene_character_assignments SET outfit_id = NULL "
            "WHERE project_id = ? AND character_id = ? AND outfit_id = ?",
            (project_id, character_id, outfit_id),
        )
        conn.execute(
            "DELETE FROM character_outfits WHERE project_id = ? AND character_id = ? AND id = ?",
            (project_id, character_id, outfit_id),
        )
    return _normalize_character_outfit(row)


# ---------------------------------------------------------------------------
# Stage 3 Helpers — Scene Character Assignments (keyed on scenes.id)
# ---------------------------------------------------------------------------

_SCENE_CHAR_ASSIGN_SELECT = """
    SELECT
        id,
        project_id,
        scene_id,
        character_id,
        outfit_id,
        consistency_override,
        appearance_override,
        sort_order,
        created_at,
        updated_at
    FROM scene_character_assignments
"""


def get_scene_by_id(project_id: str, scene_id: int) -> dict[str, Any] | None:
    """Fetch a single scene by project_id and stable primary key scene_id."""
    with get_connection() as conn:
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, scene_id),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def _sync_scene_character_ids_conn(
    conn: sqlite3.Connection,
    project_id: str,
    scene_id: int,
) -> None:
    rows = conn.execute(
        "SELECT character_id FROM scene_character_assignments "
        "WHERE project_id = ? AND scene_id = ? ORDER BY sort_order ASC, id ASC",
        (project_id, scene_id),
    ).fetchall()
    ids = [int(r["character_id"]) for r in rows]
    conn.execute(
        "UPDATE scenes SET character_ids = ?, updated_at = ? WHERE project_id = ? AND id = ?",
        (json.dumps(ids), _now_iso(), project_id, scene_id),
    )


def list_scene_character_assignments(
    project_id: str,
    scene_id: int,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE project_id = ? AND scene_id = ? "
            "ORDER BY sort_order ASC, id ASC",
            (project_id, scene_id),
        ).fetchall()
    return [dict(r) for r in rows]


def get_scene_character_assignment(
    project_id: str,
    scene_id: int,
    assignment_id: int,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE project_id = ? AND scene_id = ? AND id = ?",
            (project_id, scene_id, assignment_id),
        ).fetchone()
    return dict(row) if row is not None else None


def upsert_scene_character_assignment(
    project_id: str,
    scene_id: int,
    character_id: int,
    *,
    outfit_id: int | None = None,
    consistency_override: str | None = None,
    appearance_override: str | None = None,
    sort_order: int | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE project_id = ? AND scene_id = ? AND character_id = ?",
            (project_id, scene_id, character_id),
        ).fetchone()
        if existing is not None:
            new_order = int(existing["sort_order"]) if sort_order is None else int(sort_order)
            conn.execute(
                """
                UPDATE scene_character_assignments
                SET outfit_id = ?,
                    consistency_override = ?,
                    appearance_override = ?,
                    sort_order = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    outfit_id,
                    consistency_override,
                    appearance_override,
                    new_order,
                    now,
                    int(existing["id"]),
                ),
            )
            row_id = int(existing["id"])
        else:
            if sort_order is None:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) FROM scene_character_assignments "
                    "WHERE project_id = ? AND scene_id = ?",
                    (project_id, scene_id),
                ).fetchone()
                next_order = int(max_row[0]) + 1 if max_row else 0
            else:
                next_order = int(sort_order)
            cursor = conn.execute(
                """
                INSERT INTO scene_character_assignments (
                    project_id, scene_id, character_id, outfit_id,
                    consistency_override, appearance_override, sort_order,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    scene_id,
                    character_id,
                    outfit_id,
                    consistency_override,
                    appearance_override,
                    next_order,
                    now,
                    now,
                ),
            )
            row_id = int(cursor.lastrowid)
        _sync_scene_character_ids_conn(conn, project_id, scene_id)
        row = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE id = ?",
            (row_id,),
        ).fetchone()
    return dict(row)


_SCENE_CHAR_ASSIGN_UPDATABLE_FIELDS = {
    "outfit_id",
    "consistency_override",
    "appearance_override",
    "sort_order",
    "updated_at",
}


def update_scene_character_assignment(
    project_id: str,
    scene_id: int,
    assignment_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    updates = {
        key: value
        for key, value in fields.items()
        if key in _SCENE_CHAR_ASSIGN_UPDATABLE_FIELDS
    }
    if not updates:
        return get_scene_character_assignment(project_id, scene_id, assignment_id)
    updates["updated_at"] = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE project_id = ? AND scene_id = ? AND id = ?",
            (project_id, scene_id, assignment_id),
        ).fetchone()
        if existing is None:
            return None
        assignments = ", ".join(f"{col} = ?" for col in updates.keys())
        params = list(updates.values()) + [project_id, scene_id, assignment_id]
        conn.execute(
            f"UPDATE scene_character_assignments SET {assignments} "
            "WHERE project_id = ? AND scene_id = ? AND id = ?",
            params,
        )
        _sync_scene_character_ids_conn(conn, project_id, scene_id)
        row = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE id = ?",
            (assignment_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_scene_character_assignment(
    project_id: str,
    scene_id: int,
    assignment_id: int,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            f"{_SCENE_CHAR_ASSIGN_SELECT} WHERE project_id = ? AND scene_id = ? AND id = ?",
            (project_id, scene_id, assignment_id),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM scene_character_assignments "
            "WHERE project_id = ? AND scene_id = ? AND id = ?",
            (project_id, scene_id, assignment_id),
        )
        _sync_scene_character_ids_conn(conn, project_id, scene_id)
    return dict(row)


def set_scene_review_status(
    project_id: str,
    scene_number: int,
    status: str,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE scenes SET review_status = ?, updated_at = ? WHERE project_id = ? AND scene_number = ?",
            (status, now, project_id, scene_number),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
    return _normalize_scene(row) if row is not None else None


def set_shot_review_status(
    project_id: str,
    shot_id: int,
    status: str,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE shots SET review_status = ?, updated_at = ? WHERE project_id = ? AND id = ?",
            (status, now, project_id, shot_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            f"{_SHOT_SELECT} WHERE project_id = ? AND id = ?",
            (project_id, shot_id),
        ).fetchone()
    return _normalize_shot(row) if row is not None else None


def merge_adjacent_scenes(
    project_id: str,
    first_scene_number: int,
) -> list[dict[str, Any]] | None:
    """Merge scene N and N+1 into scene N, moving shots and renumbering remaining scenes."""
    now = _now_iso()
    with get_connection() as conn:
        s1 = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, first_scene_number),
        ).fetchone()
        s2 = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, first_scene_number + 1),
        ).fetchone()
        if s1 is None or s2 is None:
            return None

        merged_narration = "\n".join(
            part for part in (str(s1["narration"] or "").strip(), str(s2["narration"] or "").strip()) if part
        )
        merged_prompt = " | ".join(
            part for part in (str(s1["visual_prompt"] or "").strip(), str(s2["visual_prompt"] or "").strip()) if part
        )
        merged_duration = max(1, min(60, int(s1["duration_seconds"] or 3) + int(s2["duration_seconds"] or 3)))
        c1 = _parse_character_ids(s1["character_ids"]) or []
        c2 = _parse_character_ids(s2["character_ids"]) or []
        merged_chars = list(dict.fromkeys(c1 + c2)) if (c1 or c2) else None

        # Re-home any shots from s2 onto s1, preserving shot order.
        max_shot_row = conn.execute(
            "SELECT COALESCE(MAX(shot_number), 0) AS m FROM shots WHERE scene_id = ?",
            (s1["id"],),
        ).fetchone()
        offset = int(max_shot_row["m"] or 0)
        s2_shots = conn.execute(
            "SELECT id, shot_number FROM shots WHERE scene_id = ? ORDER BY shot_number ASC",
            (s2["id"],),
        ).fetchall()
        for shot_row in s2_shots:
            conn.execute(
                "UPDATE shots SET scene_id = ?, shot_number = ?, updated_at = ? WHERE id = ?",
                (s1["id"], offset + int(shot_row["shot_number"]), now, shot_row["id"]),
            )

        conn.execute(
            """
            UPDATE scenes
            SET narration = ?,
                visual_prompt = ?,
                duration_seconds = ?,
                character_ids = ?,
                clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                updated_at = ?
            WHERE id = ?
            """,
            (
                merged_narration,
                merged_prompt,
                merged_duration,
                _serialize_character_ids(merged_chars),
                now,
                s1["id"],
            ),
        )
        conn.execute("DELETE FROM scenes WHERE id = ?", (s2["id"],))
        # Compact scene numbers > first_scene_number + 1.
        later_rows = conn.execute(
            "SELECT id, scene_number FROM scenes WHERE project_id = ? AND scene_number > ? ORDER BY scene_number ASC",
            (project_id, first_scene_number + 1),
        ).fetchall()
        for r in later_rows:
            conn.execute(
                "UPDATE scenes SET scene_number = ?, updated_at = ? WHERE id = ?",
                (int(r["scene_number"]) - 1, now, r["id"]),
            )
        _mark_project_export_stale(conn, project_id)
        rows = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? ORDER BY scene_number ASC",
            (project_id,),
        ).fetchall()
    return [_normalize_scene(r) for r in rows]


def split_scene_row(
    project_id: str,
    scene_number: int,
    part_a_narration: str,
    part_b_narration: str,
    part_b_title: str,
) -> list[dict[str, Any]] | None:
    """Split a scene into two consecutive scenes N and N+1, shifting later scenes down."""
    now = _now_iso()
    with get_connection() as conn:
        orig = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        ).fetchone()
        if orig is None:
            return None

        total_dur = max(2, int(orig["duration_seconds"] or 4))
        dur_a = max(1, total_dur // 2)
        dur_b = max(1, total_dur - dur_a)

        # Shift later scenes in descending order to avoid transient collisions.
        later = conn.execute(
            "SELECT id, scene_number FROM scenes WHERE project_id = ? AND scene_number > ? ORDER BY scene_number DESC",
            (project_id, scene_number),
        ).fetchall()
        for r in later:
            conn.execute(
                "UPDATE scenes SET scene_number = ?, updated_at = ? WHERE id = ?",
                (int(r["scene_number"]) + 1, now, r["id"]),
            )

        conn.execute(
            """
            UPDATE scenes
            SET narration = ?,
                duration_seconds = ?,
                clip_stale = CASE WHEN clip_path IS NOT NULL AND clip_path != '' THEN 1 ELSE clip_stale END,
                updated_at = ?
            WHERE id = ?
            """,
            (part_a_narration, dur_a, now, orig["id"]),
        )
        conn.execute(
            """
            INSERT INTO scenes (
                project_id, scene_number, title, narration, visual_prompt,
                camera_angle, duration_seconds, keyframe_path, clip_path,
                audio_path, clip_stale, updated_at, character_ids, review_status, emotion
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, 0, ?, ?, 'draft', ?)
            """,
            (
                project_id,
                scene_number + 1,
                part_b_title,
                part_b_narration,
                orig["visual_prompt"],
                orig["camera_angle"],
                dur_b,
                now,
                orig["character_ids"],
                orig["emotion"],
            ),
        )
        _mark_project_export_stale(conn, project_id)
        rows = conn.execute(
            f"{_SCENE_SELECT} WHERE project_id = ? ORDER BY scene_number ASC",
            (project_id,),
        ).fetchall()
    return [_normalize_scene(r) for r in rows]


# ---------------------------------------------------------------------------
# Milestone D Helpers — Production Settings, Image Assets & Provider Usage
# ---------------------------------------------------------------------------


def update_project_settings(
    project_id: str,
    *,
    production_mode: str | None = None,
    aspect_ratio: str | None = None,
    offline_mode: bool | None = None,
    budget_limit_usd: float | None = None,
    clear_budget_limit: bool = False,
    budget_warn_usd: float | None = None,
    clear_budget_warn: bool = False,
) -> dict[str, Any] | None:
    now = _now_iso()
    with get_connection() as conn:
        existing = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if existing is None:
            return None
        new_mode = existing["production_mode"] if production_mode is None else production_mode
        new_ratio = existing["aspect_ratio"] if aspect_ratio is None else aspect_ratio
        new_offline = int(bool(existing["offline_mode"])) if offline_mode is None else (1 if offline_mode else 0)
        new_limit = (
            None
            if clear_budget_limit
            else (existing["budget_limit_usd"] if budget_limit_usd is None else max(0.0, float(budget_limit_usd)))
        )
        new_warn = (
            None
            if clear_budget_warn
            else (existing["budget_warn_usd"] if budget_warn_usd is None else max(0.0, float(budget_warn_usd)))
        )
        conn.execute(
            """
            UPDATE projects
            SET production_mode = ?,
                aspect_ratio = ?,
                offline_mode = ?,
                budget_limit_usd = ?,
                budget_warn_usd = ?,
                updated_at = ?
            WHERE project_id = ?
            """,
            (new_mode, new_ratio, new_offline, new_limit, new_warn, now, project_id),
        )
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row) if row is not None else None


def add_image_asset(
    project_id: str,
    file_path: str,
    *,
    original_filename: str | None = None,
    source_type: str = "imported",
    mime_type: str | None = None,
    width: int | None = None,
    height: int | None = None,
    size_bytes: int = 0,
    label: str | None = None,
    character_id: int | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO image_assets (
                project_id, file_path, original_filename, source_type,
                mime_type, width, height, size_bytes, label, character_id, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                file_path,
                original_filename,
                source_type,
                mime_type,
                width,
                height,
                int(size_bytes),
                label,
                character_id,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM image_assets WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def list_image_assets(
    project_id: str,
    source_type: str | None = None,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if source_type:
            rows = conn.execute(
                "SELECT * FROM image_assets WHERE project_id = ? AND source_type = ? ORDER BY id DESC",
                (project_id, source_type),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM image_assets WHERE project_id = ? ORDER BY id DESC",
                (project_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_image_asset(project_id: str, asset_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM image_assets WHERE project_id = ? AND id = ?",
            (project_id, asset_id),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_image_asset(project_id: str, asset_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM image_assets WHERE project_id = ? AND id = ?",
            (project_id, asset_id),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM image_assets WHERE project_id = ? AND id = ?",
            (project_id, asset_id),
        )
    return dict(row)


def log_provider_usage(
    project_id: str,
    provider: str,
    *,
    domain: str = "video",
    model: str | None = None,
    scene_number: int | None = None,
    shot_id: int | None = None,
    duration_seconds: float = 0.0,
    estimated_cost_usd: float = 0.0,
    status: str = "attempted",
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO provider_usage (
                project_id, scene_number, shot_id, domain, provider, model,
                duration_seconds, estimated_cost_usd, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                scene_number,
                shot_id,
                (domain or "video").strip().lower(),
                provider,
                model,
                float(duration_seconds),
                round(float(estimated_cost_usd), 4),
                status,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM provider_usage WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def get_monthly_usage_summary(year_month: str | None = None) -> dict[str, Any]:
    """Aggregate provider usage across all projects for the given YYYY-MM prefix."""
    ym = (year_month or datetime.now(timezone.utc).strftime("%Y-%m")).strip()[:7]
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM provider_usage WHERE substr(created_at, 1, 7) = ? ORDER BY id DESC",
            (ym,),
        ).fetchall()
    items = [dict(r) for r in rows]
    by_provider: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get("provider") or "unknown")
        bucket = by_provider.setdefault(
            key,
            {"provider": key, "domain": item.get("domain") or "video", "count": 0, "estimated_usd": 0.0},
        )
        bucket["count"] += 1
        bucket["estimated_usd"] = round(bucket["estimated_usd"] + float(item.get("estimated_cost_usd") or 0.0), 4)
    total_usd = round(sum(float(i.get("estimated_cost_usd") or 0.0) for i in items), 4)
    return {
        "month": ym,
        "count": len(items),
        "total_estimated_usd": total_usd,
        "by_provider": list(by_provider.values()),
        "notes": "Estimated (verify with provider dashboard).",
    }


def get_provider_usage_summary(project_id: str) -> dict[str, Any]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM provider_usage WHERE project_id = ? ORDER BY id DESC LIMIT 100",
            (project_id,),
        ).fetchall()
    items = [dict(r) for r in rows]
    total_usd = round(sum(float(i.get("estimated_cost_usd") or 0.0) for i in items), 4)
    return {
        "project_id": project_id,
        "count": len(items),
        "total_estimated_usd": total_usd,
        "entries": items,
        "notes": "Estimated (verify with provider dashboard).",
    }


# ---------------------------------------------------------------------------
# Milestone E Helpers — Music Settings, SFX Timeline & Audio Licensing
# ---------------------------------------------------------------------------


def update_project_music_settings(
    project_id: str,
    **fields: Any,
) -> dict[str, Any] | None:
    """Update background music mixing, trim, fade, loop, and ducking settings."""
    allowed = {
        "music_volume",
        "music_start_sec",
        "music_end_sec",
        "music_fade_in_sec",
        "music_fade_out_sec",
        "music_loop",
        "music_ducking_enabled",
        "music_duck_amount",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_project(project_id)

    db_updates: dict[str, Any] = {}
    if "music_volume" in updates and updates["music_volume"] is not None:
        db_updates["music_volume"] = max(0.0, min(1.0, float(updates["music_volume"])))
    if "music_start_sec" in updates and updates["music_start_sec"] is not None:
        db_updates["music_start_sec"] = max(0.0, float(updates["music_start_sec"]))
    if "music_end_sec" in updates:
        val = updates["music_end_sec"]
        db_updates["music_end_sec"] = None if val is None else max(0.0, float(val))
    if "music_fade_in_sec" in updates and updates["music_fade_in_sec"] is not None:
        db_updates["music_fade_in_sec"] = max(0.0, min(15.0, float(updates["music_fade_in_sec"])))
    if "music_fade_out_sec" in updates and updates["music_fade_out_sec"] is not None:
        db_updates["music_fade_out_sec"] = max(0.0, min(15.0, float(updates["music_fade_out_sec"])))
    if "music_loop" in updates and updates["music_loop"] is not None:
        db_updates["music_loop"] = 1 if bool(updates["music_loop"]) else 0
    if "music_ducking_enabled" in updates and updates["music_ducking_enabled"] is not None:
        db_updates["music_ducking_enabled"] = 1 if bool(updates["music_ducking_enabled"]) else 0
    if "music_duck_amount" in updates and updates["music_duck_amount"] is not None:
        db_updates["music_duck_amount"] = max(0.1, min(0.95, float(updates["music_duck_amount"])))

    if not db_updates:
        return get_project(project_id)

    db_updates["export_stale"] = 1
    db_updates["updated_at"] = _now_iso()
    assignments = ", ".join(f"{col} = ?" for col in db_updates.keys())
    params = list(db_updates.values()) + [project_id]

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT project_id FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            f"UPDATE projects SET {assignments} WHERE project_id = ?",
            params,
        )
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row) if row is not None else None


def add_sfx_event(
    project_id: str,
    scene_number: int,
    file_path: str,
    *,
    shot_id: int | None = None,
    original_filename: str | None = None,
    category: str = "custom",
    label: str | None = None,
    start_seconds: float = 0.0,
    volume: float = 0.6,
    fade_in_sec: float = 0.0,
    fade_out_sec: float = 0.0,
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO sfx_events (
                project_id, scene_number, shot_id, file_path, original_filename,
                category, label, start_seconds, volume, fade_in_sec, fade_out_sec,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                int(scene_number),
                shot_id,
                file_path,
                original_filename,
                (category or "custom").strip().lower(),
                label,
                max(0.0, float(start_seconds)),
                max(0.0, min(1.5, float(volume))),
                max(0.0, min(10.0, float(fade_in_sec))),
                max(0.0, min(10.0, float(fade_out_sec))),
                now,
            ),
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            "SELECT * FROM sfx_events WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def list_sfx_events(
    project_id: str,
    scene_number: int | None = None,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if scene_number is not None:
            rows = conn.execute(
                "SELECT * FROM sfx_events WHERE project_id = ? AND scene_number = ? ORDER BY start_seconds ASC, id ASC",
                (project_id, int(scene_number)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM sfx_events WHERE project_id = ? ORDER BY scene_number ASC, start_seconds ASC, id ASC",
                (project_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_sfx_event(project_id: str, sfx_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM sfx_events WHERE project_id = ? AND id = ?",
            (project_id, int(sfx_id)),
        ).fetchone()
    return dict(row) if row is not None else None


def update_sfx_event(
    project_id: str,
    sfx_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {"scene_number", "shot_id", "category", "label", "start_seconds", "volume", "fade_in_sec", "fade_out_sec"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_sfx_event(project_id, sfx_id)

    db_updates: dict[str, Any] = {}
    for k, v in updates.items():
        if k == "scene_number" and v is not None:
            db_updates[k] = max(1, int(v))
        elif k == "start_seconds" and v is not None:
            db_updates[k] = max(0.0, float(v))
        elif k == "volume" and v is not None:
            db_updates[k] = max(0.0, min(1.5, float(v)))
        elif k in {"fade_in_sec", "fade_out_sec"} and v is not None:
            db_updates[k] = max(0.0, min(10.0, float(v)))
        elif k == "category" and v is not None:
            db_updates[k] = str(v).strip().lower() or "custom"
        else:
            db_updates[k] = v

    if not db_updates:
        return get_sfx_event(project_id, sfx_id)

    assignments = ", ".join(f"{col} = ?" for col in db_updates.keys())
    params = list(db_updates.values()) + [project_id, int(sfx_id)]
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM sfx_events WHERE project_id = ? AND id = ?",
            (project_id, int(sfx_id)),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            f"UPDATE sfx_events SET {assignments} WHERE project_id = ? AND id = ?",
            params,
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            "SELECT * FROM sfx_events WHERE project_id = ? AND id = ?",
            (project_id, int(sfx_id)),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_sfx_event(project_id: str, sfx_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM sfx_events WHERE project_id = ? AND id = ?",
            (project_id, int(sfx_id)),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM sfx_events WHERE project_id = ? AND id = ?",
            (project_id, int(sfx_id)),
        )
        _mark_project_export_stale(conn, project_id)
    return dict(row)


def add_audio_license(
    project_id: str,
    media_role: str,
    *,
    file_path: str | None = None,
    original_filename: str | None = None,
    source: str | None = None,
    creator: str | None = None,
    license_type: str = "unknown",
    usage_restrictions: str | None = None,
    attribution_text: str | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO audio_licenses (
                project_id, file_path, original_filename, media_role, source,
                creator, license_type, usage_restrictions, attribution_text, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                file_path,
                original_filename,
                (media_role or "other").strip().lower(),
                source,
                creator,
                (license_type or "unknown").strip() or "unknown",
                usage_restrictions,
                attribution_text,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM audio_licenses WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def list_audio_licenses(project_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audio_licenses WHERE project_id = ? ORDER BY id ASC",
            (project_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def update_audio_license(
    project_id: str,
    license_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {
        "file_path",
        "original_filename",
        "media_role",
        "source",
        "creator",
        "license_type",
        "usage_restrictions",
        "attribution_text",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM audio_licenses WHERE project_id = ? AND id = ?",
                (project_id, int(license_id)),
            ).fetchone()
        return dict(row) if row is not None else None

    assignments = ", ".join(f"{col} = ?" for col in updates.keys())
    params = list(updates.values()) + [project_id, int(license_id)]
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM audio_licenses WHERE project_id = ? AND id = ?",
            (project_id, int(license_id)),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            f"UPDATE audio_licenses SET {assignments} WHERE project_id = ? AND id = ?",
            params,
        )
        row = conn.execute(
            "SELECT * FROM audio_licenses WHERE project_id = ? AND id = ?",
            (project_id, int(license_id)),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_audio_license(project_id: str, license_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM audio_licenses WHERE project_id = ? AND id = ?",
            (project_id, int(license_id)),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM audio_licenses WHERE project_id = ? AND id = ?",
            (project_id, int(license_id)),
        )
    return dict(row)


# ---------------------------------------------------------------------------
# Milestone F Helpers — Subtitles, Export Settings & Validation Persistence
# ---------------------------------------------------------------------------


def replace_subtitles(project_id: str, cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    now = _now_iso()
    with get_connection() as conn:
        conn.execute("DELETE FROM subtitles WHERE project_id = ?", (project_id,))
        for idx, cue in enumerate(cues, start=1):
            conn.execute(
                """
                INSERT INTO subtitles (
                    project_id, scene_number, cue_index, start_seconds, end_seconds,
                    speaker, text, position, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    max(1, int(cue.get("scene_number") or 1)),
                    int(cue.get("cue_index") or idx),
                    max(0.0, float(cue.get("start_seconds") or 0.0)),
                    max(0.1, float(cue.get("end_seconds") or 0.5)),
                    cue.get("speaker"),
                    str(cue.get("text") or ""),
                    str(cue.get("position") or "bottom"),
                    now,
                    now,
                ),
            )
        _mark_project_export_stale(conn, project_id)
        rows = conn.execute(
            "SELECT * FROM subtitles WHERE project_id = ? ORDER BY start_seconds ASC, cue_index ASC, id ASC",
            (project_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_subtitles(project_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM subtitles WHERE project_id = ? ORDER BY start_seconds ASC, cue_index ASC, id ASC",
            (project_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_subtitle_cue(
    project_id: str,
    *,
    scene_number: int,
    start_seconds: float,
    end_seconds: float,
    text: str,
    speaker: str | None = None,
    position: str = "bottom",
) -> dict[str, Any]:
    now = _now_iso()
    with get_connection() as conn:
        max_row = conn.execute(
            "SELECT COALESCE(MAX(cue_index), 0) AS m FROM subtitles WHERE project_id = ? AND scene_number = ?",
            (project_id, int(scene_number)),
        ).fetchone()
        next_idx = int(max_row["m"] or 0) + 1
        s_sec = max(0.0, float(start_seconds))
        e_sec = max(s_sec + 0.1, float(end_seconds))
        cursor = conn.execute(
            """
            INSERT INTO subtitles (
                project_id, scene_number, cue_index, start_seconds, end_seconds,
                speaker, text, position, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                max(1, int(scene_number)),
                next_idx,
                s_sec,
                e_sec,
                speaker,
                str(text),
                position or "bottom",
                now,
                now,
            ),
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            "SELECT * FROM subtitles WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def update_subtitle_cue(
    project_id: str,
    cue_id: int,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {"scene_number", "cue_index", "start_seconds", "end_seconds", "speaker", "text", "position"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM subtitles WHERE project_id = ? AND id = ?",
                (project_id, int(cue_id)),
            ).fetchone()
        return dict(row) if row is not None else None

    updates["updated_at"] = _now_iso()
    assignments = ", ".join(f"{col} = ?" for col in updates.keys())
    params = list(updates.values()) + [project_id, int(cue_id)]
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM subtitles WHERE project_id = ? AND id = ?",
            (project_id, int(cue_id)),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            f"UPDATE subtitles SET {assignments} WHERE project_id = ? AND id = ?",
            params,
        )
        _mark_project_export_stale(conn, project_id)
        row = conn.execute(
            "SELECT * FROM subtitles WHERE project_id = ? AND id = ?",
            (project_id, int(cue_id)),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_subtitle_cue(project_id: str, cue_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM subtitles WHERE project_id = ? AND id = ?",
            (project_id, int(cue_id)),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM subtitles WHERE project_id = ? AND id = ?",
            (project_id, int(cue_id)),
        )
        _mark_project_export_stale(conn, project_id)
    return dict(row)


def update_project_export_settings(
    project_id: str,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {
        "export_resolution",
        "export_fps",
        "export_crf",
        "export_audio_bitrate",
        "export_output_dir",
        "subtitle_mode",
        "subtitle_style",
        "subtitle_style_json",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_project(project_id)

    db_updates: dict[str, Any] = {}
    if "export_resolution" in updates and updates["export_resolution"]:
        db_updates["export_resolution"] = str(updates["export_resolution"]).strip()
    if "export_fps" in updates and updates["export_fps"] is not None:
        fps = int(updates["export_fps"])
        db_updates["export_fps"] = fps if fps in {24, 30, 60} else 24
    if "export_crf" in updates and updates["export_crf"] is not None:
        db_updates["export_crf"] = max(18, min(32, int(updates["export_crf"])))
    if "export_audio_bitrate" in updates and updates["export_audio_bitrate"]:
        br = str(updates["export_audio_bitrate"]).strip().lower()
        db_updates["export_audio_bitrate"] = br if br in {"96k", "128k", "192k", "256k"} else "128k"
    if "export_output_dir" in updates:
        raw_dir = updates["export_output_dir"]
        db_updates["export_output_dir"] = (str(raw_dir).strip() if raw_dir else None) or None
    if "subtitle_mode" in updates and updates["subtitle_mode"]:
        mode = str(updates["subtitle_mode"]).strip().lower()
        db_updates["subtitle_mode"] = mode if mode in {"none", "burn_in", "soft_sub"} else "none"
    if "subtitle_style" in updates:
        db_updates["subtitle_style_json"] = json.dumps(updates["subtitle_style"] or {})
    elif "subtitle_style_json" in updates:
        db_updates["subtitle_style_json"] = str(updates["subtitle_style_json"] or "{}")

    if not db_updates:
        return get_project(project_id)

    db_updates["export_stale"] = 1
    db_updates["updated_at"] = _now_iso()
    assignments = ", ".join(f"{col} = ?" for col in db_updates.keys())
    params = list(db_updates.values()) + [project_id]
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT project_id FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if existing is None:
            return None
        conn.execute(
            f"UPDATE projects SET {assignments} WHERE project_id = ?",
            params,
        )
        row = conn.execute(
            f"{_PROJECT_SELECT} WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return _normalize_project(row) if row is not None else None


def save_export_validation(
    project_id: str,
    validation: dict[str, Any],
) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE projects SET last_export_validation_json = ?, updated_at = ? WHERE project_id = ?",
            (json.dumps(validation), _now_iso(), project_id),
        )
