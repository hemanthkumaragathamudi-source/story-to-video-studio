import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.image_provider import (
    MockImageProvider,
    get_image_provider,
)


class TestImageAssets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "Assets Project", "anime")

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_image_provider_registry_and_mock_honesty(self) -> None:
        provider = get_image_provider("mock")
        self.assertIsInstance(provider, MockImageProvider)
        self.assertEqual(provider.source_type, "mock_placeholder")
        self.assertFalse(provider.is_ai_generated)

        out = self.tmp_dir / "mock_card.png"
        meta = provider.generate_with_metadata(
            prompt="Rainy neon rooftop",
            output_path=str(out),
            character_descriptions=["Kira"],
        )
        self.assertEqual(meta["source_type"], "mock_placeholder")
        self.assertFalse(meta["is_ai_generated"])
        self.assertEqual(meta["provider"], "mock")
        self.assertTrue(Path(meta["path"]).is_file())

    def test_unknown_image_provider_raises(self) -> None:
        with self.assertRaises(ValueError):
            get_image_provider("nonexistent_ai")

    def test_image_asset_crud_and_keyframe_source(self) -> None:
        a1 = database.add_image_asset(
            project_id="p1",
            file_path="storage/projects/p1/assets/asset_1.png",
            original_filename="hero.png",
            source_type="imported",
            width=1280,
            height=720,
            size_bytes=4096,
            label="Hero pose",
        )
        a2 = database.add_image_asset(
            project_id="p1",
            file_path="storage/projects/p1/assets/asset_2.svg",
            original_filename="mock.svg",
            source_type="mock_placeholder",
            size_bytes=512,
        )
        self.assertEqual(len(database.list_image_assets("p1")), 2)
        self.assertEqual(
            [x["id"] for x in database.list_image_assets("p1", source_type="imported")],
            [a1["id"]],
        )
        self.assertEqual(database.get_image_asset("p1", a1["id"])["width"], 1280)

        scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Intro",
                "narration": "Hello",
                "visual_prompt": "City",
                "camera_angle": "wide",
                "duration_seconds": 4,
                "keyframe_path": "storage/projects/p1/keyframes/scene_1.png",
                "keyframe_source": "panel",
            },
        )
        self.assertEqual(scene["keyframe_source"], "panel")

        updated = database.update_scene_keyframe(
            "p1",
            1,
            "storage/projects/p1/keyframes/scene_1.png",
            keyframe_source="imported",
        )
        self.assertEqual(updated["keyframe_source"], "imported")

        shot = database.add_shot(
            "p1",
            scene["id"],
            description="Close-up",
            keyframe_source="mock_placeholder",
            effects={"vignette": True},
        )
        self.assertEqual(shot["keyframe_source"], "mock_placeholder")
        self.assertEqual(shot["effects"], {"vignette": True})

        deleted = database.delete_image_asset("p1", a2["id"])
        self.assertIsNotNone(deleted)
        self.assertEqual(len(database.list_image_assets("p1")), 1)


if __name__ == "__main__":
    unittest.main()
