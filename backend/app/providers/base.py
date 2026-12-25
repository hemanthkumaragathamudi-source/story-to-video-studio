from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional


class VideoProvider(ABC):
    """Abstract base class for AI video generation providers."""

    @abstractmethod
    async def generate_scene(
        self,
        prompt: str,
        output_path: Path,
        image_path: Optional[Path] = None,
        duration_seconds: float = 5.0,
    ) -> Path:
        """Generate a video clip for a scene and save it to output_path."""
        raise NotImplementedError


class MockVideoProvider(VideoProvider):
    """Mock provider for local development without external API keys."""

    async def generate_scene(
        self,
        prompt: str,
        output_path: Path,
        image_path: Optional[Path] = None,
        duration_seconds: float = 5.0,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        marker_text = (
            f"MOCK VIDEO SCENE\n"
            f"prompt={prompt}\n"
            f"image_path={image_path}\n"
            f"duration_seconds={duration_seconds}\n"
        )
        output_path.write_text(marker_text, encoding="utf-8")
        return output_path
