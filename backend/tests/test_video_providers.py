import tempfile
import unittest
from pathlib import Path

from app.providers.base import (
    FFmpegLocalVideoProvider,
    MockVideoProvider,
    PROVIDER_REGISTRY,
    VideoGenerationRequest,
    VideoProvider,
    get_video_provider,
    list_registered_video_providers,
)
from app.providers.runway_provider import RUNWAY_RATIO_MAP, RunwayVideoProvider


class TestVideoProviders(unittest.TestCase):
    def test_registry_and_interface_contract(self) -> None:
        self.assertIn("ffmpeg", PROVIDER_REGISTRY)
        self.assertIn("mock", PROVIDER_REGISTRY)
        self.assertIn("runway", PROVIDER_REGISTRY)

        listed = list_registered_video_providers()
        ids = {item["provider_id"] for item in listed}
        self.assertTrue({"ffmpeg", "mock", "runway"}.issubset(ids))

        local = get_video_provider("ffmpeg")
        self.assertIsInstance(local, VideoProvider)
        self.assertIsInstance(local, FFmpegLocalVideoProvider)
        self.assertFalse(local.is_paid)
        self.assertEqual(local.estimate_cost(10.0, "16:9")["estimated_usd"], 0.0)

    def test_mock_provider_marks_is_mock_and_writes_no_fake_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fake.mp4"
            provider = MockVideoProvider()
            req = VideoGenerationRequest(
                keyframe_path="in.png",
                prompt_text="Test",
                output_path=str(out),
                duration_seconds=5.0,
            )
            res = provider.generate_clip(req)
            self.assertTrue(res.is_mock)
            self.assertFalse(res.rendered)
            self.assertFalse(out.exists())

    def test_runway_ratio_mapping_and_cost_estimate(self) -> None:
        self.assertEqual(RUNWAY_RATIO_MAP["16:9"], "1280:720")
        self.assertEqual(RUNWAY_RATIO_MAP["9:16"], "720:1280")
        self.assertEqual(RUNWAY_RATIO_MAP["1:1"], "960:960")

        rw = RunwayVideoProvider(api_key="rk_secret_123")
        self.assertTrue(rw.is_paid)
        est5 = rw.estimate_cost(5.0, "16:9")
        est9 = rw.estimate_cost(9.0, "9:16")
        self.assertEqual(est5["estimated_usd"], 0.60)
        self.assertEqual(est9["estimated_usd"], 1.20)
        self.assertIn("Estimated", est5["notes"])

        rw_turbo = RunwayVideoProvider(api_key="rk_secret_123", model="gen4_turbo")
        self.assertEqual(rw_turbo.estimate_cost(5.0, "16:9")["estimated_usd"], 0.25)
        self.assertEqual(rw_turbo.estimate_cost(9.0, "9:16")["estimated_usd"], 0.50)

        # Missing keyframe returns safe structured error without leaking key
        res = rw.generate_clip(
            VideoGenerationRequest(
                keyframe_path="/does/not/exist.png",
                prompt_text="Action",
                output_path="/tmp/out.mp4",
                duration_seconds=5.0,
                aspect_ratio="9:16",
            )
        )
        self.assertFalse(res.rendered)
        self.assertEqual(res.status, "missing_keyframe")
        self.assertNotIn("rk_secret_123", res.message)


if __name__ == "__main__":
    unittest.main()
