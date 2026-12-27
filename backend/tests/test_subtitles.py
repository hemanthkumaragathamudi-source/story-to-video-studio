import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.audio_provider import MockAudioProvider
from app.providers.image_provider import MockImageProvider
from app.services.subtitle_service import (
    escape_ffmpeg_sub_path,
    export_ass,
    export_srt,
    generate_subtitles_for_project,
    hex_to_ass_color,
    rebase_cues_for_scene,
)
from app.services.video_assembler import (
    assemble_final_video,
    check_ffmpeg_available,
    render_scene_clip,
)


class TestSubtitles(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "Subs Project", "anime")

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_generate_srt_ass_and_escape_helper(self) -> None:
        scenes = [
            {
                "scene_number": 1,
                "narration": "Hero: We move now.\nVillain: Too late!",
                "duration_seconds": 6,
                "audio_duration_seconds": 5.0,
                "dialogue_pause_seconds": 0.3,
            },
            {
                "scene_number": 2,
                "narration": "Rain fell across the city.",
                "duration_seconds": 4,
            },
        ]
        cues = generate_subtitles_for_project(scenes)
        self.assertEqual(len(cues), 3)
        self.assertEqual(cues[0]["speaker"], "Hero")
        self.assertEqual(cues[1]["speaker"], "Villain")
        self.assertGreater(cues[2]["start_seconds"], cues[1]["end_seconds"])

        saved = database.replace_subtitles("p1", cues)
        self.assertEqual(len(saved), 3)
        edited = database.update_subtitle_cue("p1", saved[0]["id"], text="Move now!")
        self.assertEqual(edited["text"], "Move now!")
        self.assertIsNotNone(database.delete_subtitle_cue("p1", saved[2]["id"]))

        srt = export_srt(saved, include_speaker_prefix=True)
        self.assertIn("-->", srt)
        self.assertIn("Hero: We move now.", srt)

        ass = export_ass(
            saved,
            style={
                "font_family": "Arial",
                "font_size": 44,
                "box_enabled": True,
                "position": "top",
                "speaker_colors": {"Hero": "#00FFAA"},
            },
            play_res_x=1280,
            play_res_y=720,
        )
        self.assertIn("[Script Info]", ass)
        self.assertIn("Style: Spk_Hero,Arial,44", ass)
        self.assertIn(",3,", ass)  # BorderStyle=3 box
        self.assertEqual(hex_to_ass_color("#FF0000"), "&H000000FF")
        self.assertIn(r"\:", escape_ffmpeg_sub_path(r"C:\tmp\test.ass"))

        local = rebase_cues_for_scene(cues, 2, scene_offset_seconds=6.0, scene_duration_seconds=4.0)
        self.assertEqual(len(local), 1)
        self.assertAlmostEqual(local[0]["start_seconds"], 0.0)

    @unittest.skipUnless(check_ffmpeg_available(), "FFmpeg not available")
    def test_real_ffmpeg_burn_in_and_soft_sub_export(self) -> None:
        kf = Path(MockImageProvider().generate_keyframe("Sub", str(self.tmp_dir / "kf.png")))
        if kf.suffix.lower() != ".png":
            self.skipTest("FFmpeg PNG unavailable")
        clip = self.tmp_dir / "clip.mp4"
        render_scene_clip(str(kf), str(clip), duration_seconds=2.5)
        audio = self.tmp_dir / "a.wav"
        MockAudioProvider().generate_narration("Hello world subtitle test", str(audio))

        cues = [
            {
                "scene_number": 1,
                "cue_index": 1,
                "start_seconds": 0.0,
                "end_seconds": 2.0,
                "speaker": "Hero",
                "text": "Burn-in test line",
                "position": "bottom",
            }
        ]
        out_burn = self.tmp_dir / "burn.mp4"
        res_burn = assemble_final_video(
            scenes=[{"scene_number": 1, "clip_path": str(clip), "audio_path": str(audio)}],
            output_path=str(out_burn),
            subtitle_cues=cues,
            subtitle_mode="burn_in",
            subtitle_style={"font_family": "Arial", "font_size": 36},
            use_segment_cache=False,
        )
        self.assertTrue(res_burn["assembled"], res_burn.get("message"))
        self.assertTrue(out_burn.is_file() and out_burn.stat().st_size > 0)

        srt_file = self.tmp_dir / "sub.srt"
        srt_file.write_text(export_srt(cues), encoding="utf-8")
        out_soft = self.tmp_dir / "soft.mp4"
        res_soft = assemble_final_video(
            scenes=[{"scene_number": 1, "clip_path": str(clip), "audio_path": str(audio)}],
            output_path=str(out_soft),
            subtitle_cues=cues,
            subtitle_mode="soft_sub",
            subtitle_srt_path=str(srt_file),
            use_segment_cache=False,
        )
        self.assertTrue(res_soft["assembled"], res_soft.get("message"))
        self.assertTrue(res_soft["soft_sub_muxed"])


if __name__ == "__main__":
    unittest.main()
