from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Callable


VALID_VIDEO_GENERATION_MODES = (
    "text_to_video",
    "image_to_video",
    "character_guided",
)

VIDEO_PROVIDER_CAPABILITIES: dict[str, dict[str, Any]] = {
    "ffmpeg": {
        "supports_text_to_video": False,
        "supports_image_to_video": True,
        "supports_multi_reference": False,
        "max_reference_images": 0,
        "supports_character_identity": False,
        "supports_multiple_characters": False,
        "supports_negative_prompt": False,
        "supports_duration": True,
        "supports_aspect_ratio": True,
        "supports_async_jobs": True,
        "supports_cancellation": True,
        "supported_resolutions": ["720p", "1080p"],
        "supports_native_audio": False,
        "supports_last_frame": False,
        "reference_forces_duration": None,
    },
    "mock": {
        "supports_text_to_video": False,
        "supports_image_to_video": True,
        "supports_multi_reference": False,
        "max_reference_images": 0,
        "supports_character_identity": False,
        "supports_multiple_characters": False,
        "supports_negative_prompt": False,
        "supports_duration": True,
        "supports_aspect_ratio": True,
        "supports_async_jobs": False,
        "supports_cancellation": False,
        "supported_resolutions": ["720p"],
        "supports_native_audio": False,
        "supports_last_frame": False,
        "reference_forces_duration": None,
    },
    "runway": {
        "supports_text_to_video": False,
        "supports_image_to_video": True,
        "supports_multi_reference": False,
        "max_reference_images": 1,
        "supports_character_identity": False,
        "supports_multiple_characters": False,
        "supports_negative_prompt": False,
        "supports_duration": True,
        "supports_aspect_ratio": True,
        "supports_async_jobs": True,
        "supports_cancellation": True,
        "supported_resolutions": ["720p"],
        "supports_native_audio": False,
        "supports_last_frame": False,
        "reference_forces_duration": None,
    },
    "veo": {
        "supports_text_to_video": True,
        "supports_image_to_video": True,
        "supports_multi_reference": True,
        "max_reference_images": 3,
        "supports_character_identity": True,
        "supports_multiple_characters": False,
        "supports_negative_prompt": False,
        "supports_duration": True,
        "supports_aspect_ratio": True,
        "supports_async_jobs": True,
        "supports_cancellation": False,
        "supported_resolutions": ["720p", "1080p"],
        "supports_native_audio": True,
        "supports_last_frame": True,
        "reference_forces_duration": 8,
        "model_configuration_required": True,
        "deprecated_models": ["veo-3.1-generate-preview"],
    },
}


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
    generation_mode: str = "image_to_video"
    reference_image_paths: list[str] = field(default_factory=list)
    character_context: str = ""
    negative_prompt: str = ""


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

    @property
    def capabilities(self) -> dict[str, Any]:
        return dict(VIDEO_PROVIDER_CAPABILITIES.get(self.provider_id, {}))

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
    from app.providers.veo_provider import VeoVideoProvider

    return {
        "ffmpeg": FFmpegLocalVideoProvider,
        "mock": MockVideoProvider,
        "runway": RunwayVideoProvider,
        "veo": VeoVideoProvider,
    }


PROVIDER_REGISTRY: dict[str, str] = {
    "ffmpeg": "app.providers.base.FFmpegLocalVideoProvider",
    "mock": "app.providers.base.MockVideoProvider",
    "runway": "app.providers.runway_provider.RunwayVideoProvider",
    "veo": "app.providers.veo_provider.VeoVideoProvider",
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
            "capabilities": dict(VIDEO_PROVIDER_CAPABILITIES["ffmpeg"]),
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
            "capabilities": dict(VIDEO_PROVIDER_CAPABILITIES["mock"]),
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
            "capabilities": dict(VIDEO_PROVIDER_CAPABILITIES["runway"]),
            "notes": "Requires Premium mode, X-Runway-Key, and explicit X-Confirm-Paid: true.",
        },
        {
            "provider_id": "veo",
            "label": "Google Veo 3.1 (BYOK Gemini Premium)",
            "is_paid": True,
            "is_mock": False,
            "available": True,
            "supported_durations": [4, 6, 8],
            "supported_aspect_ratios": ["16:9", "9:16"],
            "capabilities": dict(VIDEO_PROVIDER_CAPABILITIES["veo"]),
            "notes": (
                "Supports 1-3 reference images (forces 8s duration). Note: veo-3.1-generate-preview "
                "was sunset on Oct 22, 2026; configure an active VEO_MODEL (Gemini API or Vertex AI GA) "
                "plus Premium mode and explicit approval before live generation."
            ),
        },
    ]


def get_video_provider(provider_id: str, **kwargs: Any) -> VideoProvider:
    registry = _get_registry()
    pid = (provider_id or "ffmpeg").strip().lower()
    cls = registry.get(pid)
    if cls is None:
        raise ValueError(f"Unknown video provider: {provider_id}")
    return cls(**kwargs)


def validate_video_generation_request(
    provider: VideoProvider | dict[str, Any],
    request: VideoGenerationRequest,
    *,
    provider_id: str | None = None,
    character_count: int = 0,
) -> dict[str, Any]:
    """Validate a VideoGenerationRequest honestly against declared provider capabilities.

    Never silently drops reference images or fakes AI character consistency with FFmpeg.
    """
    if isinstance(provider, VideoProvider):
        caps = dict(provider.capabilities)
        pid = provider.provider_id
    else:
        caps = dict(provider)
        pid = (provider_id or "unknown").strip().lower()

    errors: list[str] = []
    warnings: list[str] = []
    fallback_suggestion: str | None = None

    mode = (request.generation_mode or "image_to_video").strip().lower()
    if mode not in VALID_VIDEO_GENERATION_MODES:
        errors.append(
            f"Invalid generation_mode '{mode}'. Allowed: {', '.join(VALID_VIDEO_GENERATION_MODES)}."
        )
        return {
            "valid": False,
            "errors": errors,
            "warnings": warnings,
            "fallback_suggestion": "image_to_video",
        }

    if mode == "text_to_video" and not caps.get("supports_text_to_video"):
        errors.append(f"Provider '{pid}' does not support text_to_video generation.")
        fallback_suggestion = "image_to_video"

    if mode == "image_to_video":
        if not caps.get("supports_image_to_video"):
            errors.append(f"Provider '{pid}' does not support image_to_video generation.")
        elif not (request.keyframe_path or "").strip():
            errors.append("image_to_video requires a keyframe_path image.")

    ref_count = len([p for p in (request.reference_image_paths or []) if str(p).strip()])
    max_refs = int(caps.get("max_reference_images") or 0)
    if ref_count > max_refs:
        errors.append(
            f"Provider '{pid}' supports at most {max_refs} reference image(s), "
            f"but {ref_count} reference image(s) were requested."
        )
        fallback_suggestion = fallback_suggestion or (
            "Import a composed scene keyframe and render with image_to_video on ffmpeg."
            if max_refs == 0
            else "Use a single primary keyframe with image_to_video, or switch to a multi-reference provider."
        )

    if mode == "character_guided":
        if not caps.get("supports_character_identity"):
            errors.append(
                f"Provider '{pid}' does not support AI character-identity locking "
                "(it cannot synthesize consistent characters from references)."
            )
            fallback_suggestion = fallback_suggestion or (
                "Import a character-accurate scene keyframe and animate it via image_to_video (ffmpeg or single-image Runway)."
            )
        if character_count > 1 and not caps.get("supports_multiple_characters"):
            errors.append(
                f"Provider '{pid}' does not support multiple simultaneous character references "
                f"({character_count} assigned)."
            )
            fallback_suggestion = fallback_suggestion or (
                "Compose a single multi-character keyframe manually and animate it with image_to_video."
            )

    forced_dur = caps.get("reference_forces_duration")
    if forced_dur is not None and ref_count > 0:
        req_dur = int(round(float(request.duration_seconds or 0)))
        if req_dur != int(forced_dur):
            warnings.append(
                f"Provider '{pid}' forces duration to {int(forced_dur)}s when reference images are attached "
                f"(requested {req_dur}s)."
            )

    if (request.negative_prompt or "").strip() and not caps.get("supports_negative_prompt"):
        warnings.append(f"Provider '{pid}' does not support negative_prompt; it will be ignored.")

    if (request.character_context or "").strip() and not caps.get("supports_character_identity"):
        warnings.append(
            f"Provider '{pid}' does not enforce character identity natively; "
            "character_context is prompt guidance only."
        )

    if pid == "veo" and caps.get("model_configuration_required"):
        warnings.append(
            "Veo live model configuration required: 'veo-3.1-generate-preview' was sunset on Oct 22, 2026. "
            "Configure VEO_MODEL (active Gemini Developer API replacement or Vertex AI GA) before live generation."
        )

    if pid == "mock":
        warnings.append("Mock provider is a dry-run stub and does not produce real MP4 output.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "fallback_suggestion": fallback_suggestion,
    }
