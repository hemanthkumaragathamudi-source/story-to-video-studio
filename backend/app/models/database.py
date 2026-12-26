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
        music_volume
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
        character_ids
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
        updated_at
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
    return data


def _normalize_scene(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["clip_stale"] = bool(data.get("clip_stale"))
    data["character_ids"] = _parse_character_ids(data.get("character_ids"))
    return data


def _normalize_shot(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["clip_stale"] = bool(data.get("clip_stale"))
    dur = data.get("duration_seconds")
    data["duration_seconds"] = float(dur) if dur is not None else 3.0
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
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(scene_id) REFERENCES scenes(id) ON DELETE CASCADE
            )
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


def replace_scenes(
    project_id: str,
    scenes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Replace all saved scenes for a project inside one transaction."""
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
                clip_path,
                audio_path,
                clip_stale,
                audio_duration_seconds,
                clip_duration_seconds,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
) -> dict[str, Any] | None:
    """Update a scene's keyframe_path, mark clip/export stale, and return the row."""
    now = _now_iso()
    with get_connection() as conn:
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


_CHARACTER_SELECT = """
    SELECT
        id,
        project_id,
        name,
        description,
        reference_image_path,
        voice_preset,
        body_type,
        height,
        hair,
        outfit,
        art_style
    FROM characters
"""

_CHARACTER_UPDATABLE_FIELDS = {
    "name",
    "description",
    "reference_image_path",
    "voice_preset",
    "body_type",
    "height",
    "hair",
    "outfit",
    "art_style",
}


def add_character(
    project_id: str,
    name: str,
    description: str,
    reference_image_path: str | None = None,
    voice_preset: str | None = None,
    body_type: str | None = None,
    height: str | None = None,
    hair: str | None = None,
    outfit: str | None = None,
    art_style: str | None = None,
) -> dict[str, Any]:
    """Insert a character sheet record for a project."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO characters (
                project_id,
                name,
                description,
                reference_image_path,
                voice_preset,
                body_type,
                height,
                hair,
                outfit,
                art_style
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                name,
                description,
                reference_image_path,
                voice_preset,
                body_type,
                height,
                hair,
                outfit,
                art_style,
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
        if "voice_preset" in updates:
            old_voice = str(existing["voice_preset"] or "").strip()
            new_voice = str(updates["voice_preset"] or "").strip()
            voice_changed = old_voice != new_voice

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
    """Delete a character belonging to project_id. Returns True if deleted."""
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM characters WHERE project_id = ? AND id = ?",
            (project_id, character_id),
        )
        return cursor.rowcount > 0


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
            elif key in {"narration", "visual_prompt", "camera_angle"}:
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
                camera_movement, duration_seconds, keyframe_path, clip_path,
                clip_stale, dialogue_text, sfx_path, transition, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?, ?)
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
