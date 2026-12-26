import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "storage" / "studio.db"


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection configured with Row factory and foreign keys."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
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
        updated_at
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
        updated_at
    FROM scenes
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_project(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["export_stale"] = bool(data.get("export_stale"))
    return data


def _normalize_scene(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["clip_stale"] = bool(data.get("clip_stale"))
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
