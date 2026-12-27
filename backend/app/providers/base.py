from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Callable


@dataclass
class VideoGenerationRequest:
    """Standardized input request for any local or AI video provider."""

    keyframe_path: str
    prompt_text: str
    output_path: str
    duration_seconds: float = 5.0
    aspect_ratio: str = "16:9"
    camera_movement: str = "zoom_in"
    transition: str = "cut"
    effects: dict[str, Any] = field(default_factory=dict)
    sfx_path: str | None = None
    on_process: Callable[[Any], None] | None = None


@dataclass
class VideoGenerationResult:
    """Standardized result dictionary returned by any VideoProvider."""

    status: str
    rendered: bool
    provider: str
    output_path: str | None = None
    duration_seconds: float | None = None
    aspect_ratio: str = "16:9"
    is_paid: bool = False
    is_mock: bool = False
    task_id: str | None = None
    estimated_cost_usd: float = 0.0
    error_message: str | None = None
    message: str = ""
    details: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        extra = data.pop("extra", {}) or {}
        data.update(extra)
        return data


class VideoProvider(ABC):
    """Unified abstract base class for local, mock, and hosted AI video providers."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def is_paid(self) -> bool:
        raise NotImplementedError

    @property
    def supported_durations(self) -> list[int]:
        return [5, 10]

    @property
    def supported_aspect_ratios(self) -> list[str]:
        return ["16:9", "9:16", "1:1"]

    @abstractmethod
    def estimate_cost(
        self,
        duration_seconds: float,
        aspect_ratio: str = "16:9",
    ) -> dict[str, Any]:
        """Return structured estimated cost metadata (always labeled as estimate)."""
        raise NotImplementedError

    @abstractmethod
    def generate_clip(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        """Render or generate a video clip for the given request."""
        raise NotImplementedError


class FFmpegLocalVideoProvider(VideoProvider):
    """Free local CPU animation engine backed by FFmpeg 9.0.2 filters."""

    @property
    def provider_id(self) -> str:
        return "ffmpeg"

    @property
    def is_paid(self) -> bool:
        return False

    @property
    def supported_durations(self) -> list[int]:
        return list(range(1, 61))

    def estimate_cost(
        self,
        duration_seconds: float,
        aspect_ratio: str = "16:9",
    ) -> dict[str, Any]:
        return {
            "provider": self.provider_id,
            "is_paid": False,
            "estimated_usd": 0.0,
            "duration_seconds": float(duration_seconds),
            "aspect_ratio": aspect_ratio,
            "unit": "local_free",
            "notes": "Free local FFmpeg rendering ($0.00).",
        }

    def generate_clip(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        from app.services.video_assembler import render_scene_clip

        res = render_scene_clip(
            keyframe_path=request.keyframe_path,
            output_path=request.output_path,
            duration_seconds=request.duration_seconds,
            camera_movement=request.camera_movement,
            sfx_path=request.sfx_path,
            transition=request.transition,
            effects=request.effects,
            aspect_ratio=request.aspect_ratio,
            on_process=request.on_process,
        )
        return VideoGenerationResult(
            status=str(res.get("status") or "unknown"),
            rendered=bool(res.get("rendered")),
            provider="ffmpeg",
            output_path=res.get("output_path"),
            duration_seconds=res.get("duration_seconds"),
            aspect_ratio=request.aspect_ratio,
            is_paid=False,
            is_mock=False,
            estimated_cost_usd=0.0,
            error_message=None if res.get("rendered") else str(res.get("message") or ""),
            message=str(res.get("message") or ""),
            details=res.get("details"),
            extra={
                k: v
                for k, v in res.items()
                if k
                not in {
                    "status",
                    "rendered",
                    "provider",
                    "output_path",
                    "duration_seconds",
                    "message",
                    "details",
                }
            },
        )


class MockVideoProvider(VideoProvider):
    """Explicit mock provider (never writes placeholder text as a fake .mp4)."""

    @property
    def provider_id(self) -> str:
        return "mock"

    @property
    def is_paid(self) -> bool:
        return False

    def estimate_cost(
        self,
        duration_seconds: float,
        aspect_ratio: str = "16:9",
    ) -> dict[str, Any]:
        return {
            "provider": self.provider_id,
            "is_paid": False,
            "estimated_usd": 0.0,
            "duration_seconds": float(duration_seconds),
            "aspect_ratio": aspect_ratio,
            "unit": "mock",
            "notes": "Mock provider (no video file generated).",
        }

    def generate_clip(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        return VideoGenerationResult(
            status="mock_only",
            rendered=False,
            provider=self.provider_id,
            output_path=None,
            duration_seconds=float(request.duration_seconds),
            aspect_ratio=request.aspect_ratio,
            is_paid=False,
            is_mock=True,
            estimated_cost_usd=0.0,
            message="Mock video provider does not generate real MP4 files. Use FFmpeg Local or an approved paid provider.",
        )


def _get_registry() -> dict[str, type[VideoProvider]]:
    from app.providers.runway_provider import RunwayVideoProvider

    return {
        "ffmpeg": FFmpegLocalVideoProvider,
        "mock": MockVideoProvider,
        "runway": RunwayVideoProvider,
    }


PROVIDER_REGISTRY: dict[str, str] = {
    "ffmpeg": "app.providers.base.FFmpegLocalVideoProvider",
    "mock": "app.providers.base.MockVideoProvider",
    "runway": "app.providers.runway_provider.RunwayVideoProvider",
}


def list_registered_video_providers() -> list[dict[str, Any]]:
    """Return metadata for all registered video providers (never exposes API keys)."""
    from app.services.video_assembler import check_ffmpeg_available

    ffmpeg_ok = check_ffmpeg_available()
    return [
        {
            "provider_id": "ffmpeg",
            "label": "FFmpeg Local Animation Engine",
            "is_paid": False,
            "is_mock": False,
            "available": ffmpeg_ok,
            "supported_durations": list(range(1, 61)),
            "supported_aspect_ratios": ["16:9", "9:16", "1:1"],
            "notes": "Free local CPU rendering with Ken Burns motion and anime VFX.",
        },
        {
            "provider_id": "mock",
            "label": "Mock Video Provider",
            "is_paid": False,
            "is_mock": True,
            "available": True,
            "supported_durations": [5, 10],
            "supported_aspect_ratios": ["16:9", "9:16", "1:1"],
            "notes": "Dry-run stub only; does not produce MP4 files.",
        },
        {
            "provider_id": "runway",
            "label": "Runway Gen-4.5 (BYOK Premium)",
            "is_paid": True,
            "is_mock": False,
            "available": True,
            "supported_durations": [5, 10],
            "supported_aspect_ratios": ["16:9", "9:16", "1:1"],
            "notes": "Requires Premium mode, X-Runway-Key, and explicit X-Confirm-Paid: true.",
        },
    ]


def get_video_provider(provider_id: str, **kwargs: Any) -> VideoProvider:
    registry = _get_registry()
    pid = (provider_id or "ffmpeg").strip().lower()
    cls = registry.get(pid)
    if cls is None:
        raise ValueError(f"Unknown video provider: {provider_id}")
    return cls(**kwargs)
