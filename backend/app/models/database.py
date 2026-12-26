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
                final_video_path TEXT
            )
            """
        )
        _ensure_column(conn, "projects", "final_video_path", "TEXT")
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
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )
        _ensure_column(conn, "scenes", "keyframe_path", "TEXT")
        _ensure_column(conn, "scenes", "clip_path", "TEXT")
        _ensure_column(conn, "scenes", "audio_path", "TEXT")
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
    created_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO projects (project_id, title, style, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(project_id) DO UPDATE SET
                title = excluded.title,
                style = excluded.style
            """,
            (project_id, title, style, created_at),
        )
        row = conn.execute(
            "SELECT project_id, title, style, created_at, final_video_path FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return dict(row)


def get_project(project_id: str) -> dict[str, Any] | None:
    """Fetch a single project by ID, or None if not found."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT project_id, title, style, created_at, final_video_path FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def list_projects() -> list[dict[str, Any]]:
    """Return all saved projects, most recently created first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT project_id, title, style, created_at, final_video_path FROM projects ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def update_project_final_video(
    project_id: str,
    final_video_path: str,
) -> dict[str, Any] | None:
    """Update a project's final_video_path and return the updated project row."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE projects
            SET final_video_path = ?
            WHERE project_id = ?
            """,
            (final_video_path, project_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT project_id, title, style, created_at, final_video_path FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def replace_scenes(
    project_id: str,
    scenes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Replace all saved scenes for a project inside one transaction."""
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
                audio_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                )
                for scene in scenes
            ],
        )
        rows = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_scenes(project_id: str) -> list[dict[str, Any]]:
    """Return all saved scenes for a project ordered by scene_number."""
    with get_connection() as conn:
        rows = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def append_scene(
    project_id: str,
    scene: dict[str, Any],
) -> dict[str, Any]:
    """Insert a single scene without removing existing scenes for the project."""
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
                audio_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            ),
        )
        row = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def get_scene(project_id: str, scene_number: int) -> dict[str, Any] | None:
    """Fetch a single scene by project_id and scene_number."""
    with get_connection() as conn:
        row = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_scene(project_id: str, scene_number: int) -> dict[str, Any] | None:
    """Delete a single scene row and return the deleted scene dict, or None."""
    with get_connection() as conn:
        row = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM scenes WHERE project_id = ? AND scene_number = ?",
            (project_id, scene_number),
        )
    return dict(row)


def update_scene_keyframe(
    project_id: str,
    scene_number: int,
    keyframe_path: str,
) -> dict[str, Any] | None:
    """Update a scene's keyframe_path and return the updated scene row."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE scenes
            SET keyframe_path = ?
            WHERE project_id = ? AND scene_number = ?
            """,
            (keyframe_path, project_id, scene_number),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number),
        ).fetchone()
    return dict(row) if row is not None else None


def update_scene_clip(
    project_id: str,
    scene_number: int,
    clip_path: str,
) -> dict[str, Any] | None:
    """Update a scene's clip_path and return the updated scene row."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE scenes
            SET clip_path = ?
            WHERE project_id = ? AND scene_number = ?
            """,
            (clip_path, project_id, scene_number),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number),
        ).fetchone()
    return dict(row) if row is not None else None


def update_scene_audio(
    project_id: str,
    scene_number: int,
    audio_path: str,
) -> dict[str, Any] | None:
    """Update a scene's audio_path and return the updated scene row."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE scenes
            SET audio_path = ?
            WHERE project_id = ? AND scene_number = ?
            """,
            (audio_path, project_id, scene_number),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            """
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
                audio_path
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number),
        ).fetchone()
    return dict(row) if row is not None else None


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
        cursor = conn.execute(
            f"UPDATE characters SET {assignments} WHERE project_id = ? AND id = ?",
            params,
        )
        if cursor.rowcount == 0:
            return None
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
