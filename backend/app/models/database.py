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


def init_db() -> None:
    """Create SQLite tables if they do not already exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                project_id TEXT PRIMARY KEY,
                title TEXT,
                style TEXT,
                created_at TEXT
            )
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
                FOREIGN KEY(project_id) REFERENCES projects(project_id)
            )
            """
        )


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
            "SELECT project_id, title, style, created_at FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return dict(row)


def get_project(project_id: str) -> dict[str, Any] | None:
    """Fetch a single project by ID, or None if not found."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT project_id, title, style, created_at FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def list_projects() -> list[dict[str, Any]]:
    """Return all saved projects, most recently created first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT project_id, title, style, created_at FROM projects ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
    return [dict(row) for row in rows]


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
                duration_seconds
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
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
                duration_seconds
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
                duration_seconds
            FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]
