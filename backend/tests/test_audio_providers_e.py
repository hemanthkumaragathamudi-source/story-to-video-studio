import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import main
from app.models import database
from app.providers.audio_provider import (
    AUDIO_PROVIDER_REGISTRY,
    KokoroONNXAudioProvider,
    MockAudioProvider,
    PiperTTSAudioProvider,
    get_audio_provider,
    list_audio_providers,
    normalize_voice_pitch,
    normalize_voice_rate,
    resolve_voice_profile_for_speaker,
)


class TestAudioProvidersE(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self.storage_dir = self.tmp_dir / "storage"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_storage = mock.patch.object(main, "PROJECTS_DIR", self.storage_dir / "projects")
        self._p_db.start()
        self._p_root.start()
        self._p_storage.start()
        database.init_db()
        database.upsert_project("p1", "Voice E Project", "anime")

    def tearDown(self) -> None:
        self._p_storage.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_registry_and_optional_local_providers(self) -> None:
        for pid in ("edge_tts", "mock", "elevenlabs", "piper", "kokoro_onnx"):
            self.assertIn(pid, AUDIO_PROVIDER_REGISTRY)
        self.assertIsInstance(get_audio_provider("mock"), MockAudioProvider)
        with self.assertRaises(ValueError):
            get_audio_provider("unknown_tts")

        listed = {x["provider_id"]: x for x in list_audio_providers()}
        self.assertTrue(listed["edge_tts"]["is_default"])
        self.assertTrue(listed["edge_tts"]["supports_rate_pitch"])
        self.assertTrue(listed["mock"]["installed"])

        piper = PiperTTSAudioProvider(model_path="")
        with self.assertRaises(RuntimeError):
            piper.generate_narration("hello", str(self.tmp_dir / "p.wav"))
        kokoro = KokoroONNXAudioProvider(model_path="")
        with self.assertRaises(RuntimeError):
            kokoro.generate_narration("hello", str(self.tmp_dir / "k.wav"))

    def test_rate_and_pitch_clamping(self) -> None:
        self.assertEqual(normalize_voice_rate("+15%"), "+15%")
        self.assertEqual(normalize_voice_rate("120"), "+50%")
        self.assertEqual(normalize_voice_rate("-90%"), "-50%")
        self.assertEqual(normalize_voice_rate("bad"), "+0%")
        self.assertEqual(normalize_voice_pitch("-10Hz"), "-10Hz")
        self.assertEqual(normalize_voice_pitch("+80"), "+30Hz")
        self.assertEqual(normalize_voice_pitch("-55hz"), "-30Hz")
        self.assertEqual(normalize_voice_pitch("nope"), "+0Hz")

    def test_character_voice_profile_and_scene_character_ids(self) -> None:
        c1 = database.add_character(
            "p1",
            "Hero",
            "Protagonist",
            voice_preset="en-US-AndrewNeural",
            voice_rate="+12%",
            voice_pitch="-5Hz",
            voice_language="en-US",
            voice_provider="mock",
        )
        c2 = database.add_character(
            "p1",
            "Villain",
            "Antagonist",
            voice_preset="en-GB-RyanNeural",
            voice_rate="-15%",
            voice_pitch="-12Hz",
            voice_language="en-GB",
            voice_provider="mock",
        )
        chars = database.list_characters("p1")
        prof = resolve_voice_profile_for_speaker("villain", chars)
        self.assertEqual(prof["voice_preset"], "en-GB-RyanNeural")
        self.assertEqual(prof["rate"], "-15%")
        self.assertEqual(prof["pitch"], "-12Hz")

        narr_scoped = resolve_voice_profile_for_speaker(
            None,
            chars,
            allowed_character_ids=[c2["id"]],
        )
        self.assertEqual(narr_scoped["voice_preset"], c2["voice_preset"])

        scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Meet",
                "narration": "A quiet street.",
                "visual_prompt": "Street",
                "camera_angle": "wide",
                "duration_seconds": 4,
            },
        )
        database.update_scene("p1", 1, character_ids=[c1["id"]], dialogue_pause_seconds=0.6)
        reloaded = database.get_scene("p1", 1)
        self.assertAlmostEqual(reloaded["dialogue_pause_seconds"], 0.6)

        res = main._synthesize_scene_audio_sync("p1", reloaded)
        self.assertEqual(res["audio"]["provider"], "mock")
        self.assertTrue((self.tmp_dir / res["scene"]["audio_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
