import tempfile
import unittest
from pathlib import Path

from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import (
    ASPECT_RATIO_DIMENSIONS,
    SUPPORTED_CAMERA_MOVEMENTS,
    SUPPORTED_TRANSITIONS,
    SUPPORTED_VFX_KEYS,
    _build_vfx_filters,
    _build_zoompan_filter,
    check_ffmpeg_available,
    render_scene_clip,
    render_shots_to_scene_clip,
    validate_vfx_effects,
)


class TestAnimationAndVfx(unittest.TestCase):
    def test_supported_sets_expanded(self) -> None:
        self.assertGreaterEqual(len(SUPPORTED_CAMERA_MOVEMENTS), 14)
        self.assertIn("crossfade", SUPPORTED_TRANSITIONS)
        self.assertIn("flash_white", SUPPORTED_TRANSITIONS)
        self.assertIn("vignette", SUPPORTED_VFX_KEYS)
        self.assertIn("screen_shake", SUPPORTED_VFX_KEYS)
        self.assertEqual(ASPECT_RATIO_DIMENSIONS["9:16"], (720, 1280))
        self.assertEqual(ASPECT_RATIO_DIMENSIONS["1:1"], (960, 960))

    def test_validate_vfx_effects(self) -> None:
        ok, msg = validate_vfx_effects({"vignette": True, "rain": False})
        self.assertTrue(ok, msg)
        ok_bad, _ = validate_vfx_effects({"laser_beams": True})
        self.assertFalse(ok_bad)
        ok_type, _ = validate_vfx_effects(["vignette"])  # type: ignore[arg-type]
        self.assertFalse(ok_type)

    def test_build_zoompan_and_vfx_filters(self) -> None:
        for movement in SUPPORTED_CAMERA_MOVEMENTS:
            flt = _build_zoompan_filter(movement, duration=3.0, fps=24, out_width=1280, out_height=720)
            self.assertIn("zoompan=", flt)
            self.assertIn("1280x720", flt)

        vfx = _build_vfx_filters(
            {
                "vignette": True,
                "dramatic_lighting": True,
                "rain": True,
                "fog": True,
                "impact_flash": True,
            },
            duration=3.0,
            width=1280,
            height=720,
        )
        self.assertTrue(any("vignette" in f for f in vfx))
        self.assertTrue(any("eq=" in f for f in vfx))
        self.assertTrue(any("noise=" in f for f in vfx))
        self.assertTrue(any("drawbox" in f for f in vfx))

        self.assertEqual(_build_vfx_filters({}, duration=3.0, width=1280, height=720), [])

    @unittest.skipUnless(check_ffmpeg_available(), "FFmpeg not available")
    def test_render_with_vfx_and_crossfade_shots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            provider = MockImageProvider()
            kf1 = Path(provider.generate_keyframe("Panel 1", str(tdir / "p1.png")))
            kf2 = Path(provider.generate_keyframe("Panel 2", str(tdir / "p2.png")))
            if kf1.suffix.lower() != ".png" or kf2.suffix.lower() != ".png":
                self.skipTest("FFmpeg PNG generation unavailable")

            out_vfx = tdir / "vfx.mp4"
            res = render_scene_clip(
                keyframe_path=str(kf1),
                output_path=str(out_vfx),
                duration_seconds=2.0,
                camera_movement="impact_zoom",
                effects={"vignette": True, "dramatic_lighting": True},
                aspect_ratio="1:1",
            )
            self.assertTrue(res["rendered"], res.get("message"))
            self.assertTrue(out_vfx.is_file() and out_vfx.stat().st_size > 0)

            out_xf = tdir / "xfade.mp4"
            shots = [
                {
                    "id": 1,
                    "shot_number": 1,
                    "keyframe_path": str(kf1),
                    "duration_seconds": 1.5,
                    "camera_movement": "zoom_in",
                    "transition": "cut",
                },
                {
                    "id": 2,
                    "shot_number": 2,
                    "keyframe_path": str(kf2),
                    "duration_seconds": 1.5,
                    "camera_movement": "pan_right",
                    "transition": "crossfade",
                },
            ]
            xf_res = render_shots_to_scene_clip(
                shots=shots,
                output_path=str(out_xf),
                aspect_ratio="16:9",
            )
            self.assertTrue(xf_res["rendered"], xf_res.get("message"))
            self.assertTrue(out_xf.is_file() and out_xf.stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
