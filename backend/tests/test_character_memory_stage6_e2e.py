import asyncio
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import UploadFile

from app import main
from app.models import database
from app.providers.image_provider import MockImageProvider
from app.services.character_prompt_builder import build_scene_reference_bundle


class TestCharacterMemoryStage6E2E(unittest.TestCase):
    """End-to-end Stage 6 persistence fixture: 2 chars, 3 refs each, 2 outfits, 5 scenes."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage6_e2e.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("e2e", "E2E Character Memory", "anime")

        sample_png = self.tmp_dir / "sample.png"
        MockImageProvider().generate_keyframe("Stage 6 E2E", str(sample_png))
        self.png_bytes = sample_png.read_bytes()

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_full_2char_3ref_2outfit_5scene_persistence_lifecycle(self) -> None:
        # 1. Create 2 characters with distinct traits, voices, and consistency modes.
        sora = asyncio.run(
            main.create_project_character(
                "e2e",
                main.CharacterCreateRequest(
                    name="Sora",
                    description="Lead wind mage",
                    voice_preset="en-US-AndrewNeural",
                    body_type="lean athletic",
                    height="176 cm",
                    hair="spiky silver",
                    eye_color="amber",
                    facial_features="thin scar across left brow",
                    character_role="protagonist",
                    consistency_mode="locked",
                    consistency_instructions="Keep left brow scar visible.",
                ),
            )
        )
        kiri = asyncio.run(
            main.create_project_character(
                "e2e",
                main.CharacterCreateRequest(
                    name="Kiri",
                    description="Stoic armored knight",
                    voice_preset="en-US-AvaNeural",
                    body_type="tall muscular",
                    height="185 cm",
                    hair="long black ponytail",
                    eye_color="slate blue",
                    facial_features="sharp jawline",
                    character_role="deuteragonist",
                    consistency_mode="custom",
                    consistency_instructions="Maintain silver shoulder pauldrons.",
                ),
            )
        )
        sora_id, kiri_id = int(sora["id"]), int(kiri["id"])

        # 2. Create 2 outfits for Sora (default + alternate Battle outfit) and 1 for Kiri.
        sora_casual = asyncio.run(
            main.create_character_outfit(
                "e2e",
                sora_id,
                main.CharacterOutfitCreateRequest(
                    name="Academy Casual",
                    description="White hoodie and dark trousers",
                    is_default=True,
                ),
            )
        )
        sora_battle = asyncio.run(
            main.create_character_outfit(
                "e2e",
                sora_id,
                main.CharacterOutfitCreateRequest(
                    name="Storm Battle Cloak",
                    description="Dark indigo cloak with silver clasp",
                    is_default=False,
                ),
            )
        )
        kiri_armor = asyncio.run(
            main.create_character_outfit(
                "e2e",
                kiri_id,
                main.CharacterOutfitCreateRequest(
                    name="Royal Guard Armor",
                    description="Matte steel plate with crimson cape",
                    is_default=True,
                ),
            )
        )

        # 3. Upload 3 valid PNG reference images per character (1 primary each).
        sora_ref_front = asyncio.run(
            main.upload_character_extra_reference(
                "e2e",
                sora_id,
                file=UploadFile(filename="sora_front.png", file=io.BytesIO(self.png_bytes)),
                label="Sora Front",
                category="front",
                is_primary=True,
            )
        )
        sora_ref_side = asyncio.run(
            main.upload_character_extra_reference(
                "e2e",
                sora_id,
                file=UploadFile(filename="sora_side.png", file=io.BytesIO(self.png_bytes)),
                label="Sora Side",
                category="side",
                is_primary=False,
            )
        )
        sora_ref_battle = asyncio.run(
            main.upload_character_extra_reference(
                "e2e",
                sora_id,
                file=UploadFile(filename="sora_battle.png", file=io.BytesIO(self.png_bytes)),
                label="Sora Battle",
                category="outfit",
                is_primary=False,
                outfit_id=str(sora_battle["id"]),
            )
        )

        kiri_ref_front = asyncio.run(
            main.upload_character_extra_reference(
                "e2e",
                kiri_id,
                file=UploadFile(filename="kiri_front.png", file=io.BytesIO(self.png_bytes)),
                label="Kiri Front",
                category="front",
                is_primary=True,
            )
        )
        kiri_ref_side = asyncio.run(
            main.upload_character_extra_reference(
                "e2e",
                kiri_id,
                file=UploadFile(filename="kiri_side.png", file=io.BytesIO(self.png_bytes)),
                label="Kiri Side",
                category="side",
                is_primary=False,
            )
        )
        kiri_ref_armor = asyncio.run(
            main.upload_character_extra_reference(
                "e2e",
                kiri_id,
                file=UploadFile(filename="kiri_armor.png", file=io.BytesIO(self.png_bytes)),
                label="Kiri Armor",
                category="outfit",
                is_primary=False,
                outfit_id=str(kiri_armor["id"]),
            )
        )

        # 4. Create 5 scenes (solo, solo, duo, outfit switch in Scene 4, duo + override).
        kf_rel = "storage/projects/e2e/keyframes/scene_1.png"
        kf_file = self.tmp_dir / kf_rel
        kf_file.parent.mkdir(parents=True, exist_ok=True)
        kf_file.write_bytes(self.png_bytes)

        scenes = []
        for idx, (title, narr, visual) in enumerate(
            [
                ("Dawn Courtyard", "Sora stretches before class.", "Sunny academy courtyard"),
                ("Watchtower", "Kiri scans the valley.", "Stone watchtower at dusk"),
                ("Bridge Meeting", "Sora and Kiri exchange warnings.", "Mist-covered bridge"),
                ("Storm Gate", "Sora dons the battle cloak.", "Lightning over iron gate"),
                ("Final Stand", "Sora and Kiri stand shoulder to shoulder.", "Rainy fortress wall"),
            ],
            start=1,
        ):
            scenes.append(
                database.append_scene(
                    "e2e",
                    {
                        "scene_number": idx,
                        "title": title,
                        "narration": narr,
                        "visual_prompt": visual,
                        "camera_angle": "wide",
                        "duration_seconds": 5,
                        "keyframe_path": kf_rel,
                    },
                )
            )

        s1, s2, s3, s4, s5 = (int(s["id"]) for s in scenes)
        # Scene 1: Sora solo (default casual outfit)
        asyncio.run(main.assign_character_to_scene("e2e", s1, main.SceneCharacterAssignRequest(character_id=sora_id)))
        # Scene 2: Kiri solo (default armor)
        asyncio.run(main.assign_character_to_scene("e2e", s2, main.SceneCharacterAssignRequest(character_id=kiri_id)))
        # Scene 3: Duo (both defaults)
        asyncio.run(main.assign_character_to_scene("e2e", s3, main.SceneCharacterAssignRequest(character_id=sora_id)))
        asyncio.run(main.assign_character_to_scene("e2e", s3, main.SceneCharacterAssignRequest(character_id=kiri_id)))
        # Scene 4: Sora outfit switch to Battle Cloak + appearance override
        asyncio.run(
            main.assign_character_to_scene(
                "e2e",
                s4,
                main.SceneCharacterAssignRequest(
                    character_id=sora_id,
                    outfit_id=int(sora_battle["id"]),
                    appearance_override="Cloak soaked in rain, wind-blown hair",
                ),
            )
        )
        # Scene 5: Duo with Sora Battle Cloak + Kiri custom consistency note
        asyncio.run(
            main.assign_character_to_scene(
                "e2e",
                s5,
                main.SceneCharacterAssignRequest(
                    character_id=sora_id,
                    outfit_id=int(sora_battle["id"]),
                ),
            )
        )
        asyncio.run(
            main.assign_character_to_scene(
                "e2e",
                s5,
                main.SceneCharacterAssignRequest(
                    character_id=kiri_id,
                    outfit_id=int(kiri_armor["id"]),
                    appearance_override="Cape torn across right edge",
                ),
            )
        )

        # 5. Reopen SQLite directly (simulating full restart) and verify persistence on disk.
        ro = sqlite3.connect(self.db_path)
        ro.row_factory = sqlite3.Row
        self.assertEqual(ro.execute("SELECT COUNT(*) FROM characters WHERE project_id='e2e'").fetchone()[0], 2)
        self.assertEqual(ro.execute("SELECT COUNT(*) FROM character_outfits WHERE project_id='e2e'").fetchone()[0], 3)
        ref_rows = ro.execute("SELECT image_path FROM character_references WHERE project_id='e2e'").fetchall()
        self.assertEqual(len(ref_rows), 6)
        for rr in ref_rows:
            self.assertTrue((self.tmp_dir / rr["image_path"]).is_file())
        self.assertEqual(ro.execute("SELECT COUNT(*) FROM scenes WHERE project_id='e2e'").fetchone()[0], 5)
        self.assertEqual(
            ro.execute("SELECT COUNT(*) FROM scene_character_assignments WHERE project_id='e2e'").fetchone()[0],
            7,
        )
        ro.close()

        # 6. Reorder scenes [s4, s1, s2, s3, s5] and confirm scene_id assignments stay intact.
        reordered = database.apply_scene_reorder(
            "e2e",
            [
                {"id": s4, "new_scene_number": 1, "keyframe_path": kf_rel, "clip_path": None, "audio_path": None},
                {"id": s1, "new_scene_number": 2, "keyframe_path": kf_rel, "clip_path": None, "audio_path": None},
                {"id": s2, "new_scene_number": 3, "keyframe_path": kf_rel, "clip_path": None, "audio_path": None},
                {"id": s3, "new_scene_number": 4, "keyframe_path": kf_rel, "clip_path": None, "audio_path": None},
                {"id": s5, "new_scene_number": 5, "keyframe_path": kf_rel, "clip_path": None, "audio_path": None},
            ],
        )
        self.assertEqual([int(s["id"]) for s in reordered], [s4, s1, s2, s3, s5])
        s4_assigns = database.list_scene_character_assignments("e2e", s4)
        self.assertEqual(len(s4_assigns), 1)
        self.assertEqual(int(s4_assigns[0]["outfit_id"]), int(sora_battle["id"]))
        self.assertEqual(s4_assigns[0]["appearance_override"], "Cloak soaked in rain, wind-blown hair")

        # 7. Compile deterministic reference bundles for Scene 1 (default casual) and Scene 4 (battle switch).
        b1 = asyncio.run(main.get_scene_reference_bundle("e2e", s1))
        self.assertIn("Academy Casual", b1["prompt_text"])
        self.assertEqual(
            [int(r["ref_id"]) for r in b1["reference_images"]],
            [int(sora_ref_front["id"]), int(sora_ref_side["id"]), int(sora_ref_battle["id"])],
        )

        b4 = asyncio.run(main.get_scene_reference_bundle("e2e", s4))
        self.assertIn("Storm Battle Cloak", b4["prompt_text"])
        self.assertIn("Cloak soaked in rain", b4["prompt_text"])
        # Primary first -> battle outfit match second -> remaining general ref third.
        self.assertEqual(
            [int(r["ref_id"]) for r in b4["reference_images"]],
            [int(sora_ref_front["id"]), int(sora_ref_battle["id"]), int(sora_ref_side["id"])],
        )
        self.assertTrue(b4["reference_images"][1]["matches_assigned_outfit"])

        # Confirm pure function matches API bundle identically.
        chars_by_id, outfits_by_id, refs_by_char, defaults = main._collect_scene_memory_maps("e2e")
        b4_direct = build_scene_reference_bundle(
            database.get_scene_by_id("e2e", s4),
            s4_assigns,
            chars_by_id,
            outfits_by_id,
            refs_by_char,
            default_outfits_by_char_id=defaults,
        )
        self.assertEqual(b4_direct["prompt_text"], b4["prompt_text"])
        self.assertEqual(
            [r["ref_id"] for r in b4_direct["reference_images"]],
            [r["ref_id"] for r in b4["reference_images"]],
        )

        # 8. Dry-run POST .../video/prepare ($0.00) against ffmpeg, mock, and runway.
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            p_ff = asyncio.run(
                main.prepare_scene_video_request(
                    "e2e",
                    s4,
                    main.VideoPrepareRequest(provider_id="ffmpeg", generation_mode="image_to_video", use_character_memory=False),
                )
            )
            p_mk = asyncio.run(
                main.prepare_scene_video_request(
                    "e2e",
                    s4,
                    main.VideoPrepareRequest(provider_id="mock", generation_mode="character_guided"),
                )
            )
            p_rw = asyncio.run(
                main.prepare_scene_video_request(
                    "e2e",
                    s5,
                    main.VideoPrepareRequest(provider_id="runway", generation_mode="character_guided"),
                )
            )
        rw_cls.assert_not_called()
        self.assertTrue(p_ff["validation"]["valid"])
        self.assertEqual(p_ff["estimated_cost_usd"], 0.0)
        self.assertFalse(p_mk["validation"]["valid"])
        self.assertTrue(any("dry-run stub" in w.lower() for w in p_mk["validation"]["warnings"]))
        self.assertFalse(p_rw["validation"]["valid"])
        self.assertTrue(p_rw["requires_paid_approval"])
        self.assertTrue(p_rw["blocked_by_production_mode"])
        self.assertEqual(p_rw["estimated_cost_usd"], 0.60)

        database.update_project_settings("e2e", production_mode="premium", offline_mode=True, budget_limit_usd=0.05)
        p_rw_guarded = asyncio.run(
            main.prepare_scene_video_request(
                "e2e",
                s5,
                main.VideoPrepareRequest(provider_id="runway", generation_mode="image_to_video"),
            )
        )
        self.assertTrue(p_rw_guarded["blocked_by_offline"])
        self.assertTrue(p_rw_guarded["would_exceed_budget"])

        # 9. Delete Sora -> removes Sora's 3 files + scrubs scenes.character_ids; Kiri untouched.
        sora_files = [self.tmp_dir / r["image_path"] for r in (sora_ref_front, sora_ref_side, sora_ref_battle)]
        kiri_files = [self.tmp_dir / r["image_path"] for r in (kiri_ref_front, kiri_ref_side, kiri_ref_armor)]

        del_res = asyncio.run(main.remove_project_character("e2e", sora_id))
        self.assertTrue(del_res["deleted"])
        self.assertEqual(del_res["removed_files"], 3)
        for sf in sora_files:
            self.assertFalse(sf.exists())
        for kf in kiri_files:
            self.assertTrue(kf.is_file())

        self.assertEqual(database.get_scene_by_id("e2e", s3)["character_ids"], [kiri_id])
        self.assertEqual(database.get_scene_by_id("e2e", s5)["character_ids"], [kiri_id])
        self.assertEqual(database.get_scene_by_id("e2e", s1)["character_ids"], [])
        self.assertEqual(len(database.list_character_references("e2e", kiri_id)), 3)

        # 10. Verify zero secrets appear in responses or SQLite rows.
        dump = json.dumps(
            {
                "chars": asyncio.run(main.get_project_characters("e2e")),
                "b4": b4,
                "p_rw": p_rw,
                "usage": database.get_provider_usage_summary("e2e"),
            }
        )
        for needle in ("AIza", "gsk_", "sk-", "rk_secret", "xi-api-key"):
            self.assertNotIn(needle, dump)
        self.assertEqual(database.get_provider_usage_summary("e2e")["count"], 0)


if __name__ == "__main__":
    unittest.main()
