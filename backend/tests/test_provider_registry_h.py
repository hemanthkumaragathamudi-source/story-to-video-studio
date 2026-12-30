import unittest
from unittest import mock

from app.providers import registry
from app.providers.registry import list_all_providers, ping_provider


class TestProviderRegistryH(unittest.TestCase):
    def test_unified_descriptor_schema_across_all_domains(self) -> None:
        providers = list_all_providers()
        domains = {p["domain"] for p in providers}
        self.assertEqual(domains, {"llm", "vision", "ocr", "image", "video", "audio"})
        required_keys = {
            "id",
            "domain",
            "label",
            "is_paid",
            "is_local",
            "available",
            "requires_key",
            "fallback_id",
            "notes",
        }
        for desc in providers:
            self.assertTrue(required_keys.issubset(desc.keys()))
            self.assertIsInstance(desc["available"], bool)

    def test_rapidocr_reports_bool_false_when_uninstalled(self) -> None:
        with mock.patch.object(
            registry,
            "check_local_ocr_available",
            return_value={"local_ocr_available": False, "engine": None},
        ):
            rapid = next(p for p in list_all_providers() if p["id"] == "rapidocr")
            self.assertIs(rapid["available"], False)
            self.assertNotIn("ready", rapid["notes"].lower())

            ping = ping_provider("rapidocr")
            self.assertIs(ping["available"], False)
            self.assertEqual(ping["status"], "not_installed")

    def test_ping_local_offline_and_missing_key(self) -> None:
        local = ping_provider("rule_based")
        self.assertTrue(local["available"])
        self.assertEqual(local["status"], "ready")

        offline_blk = ping_provider("gemini", gemini_key="g_secret", offline_mode=True)
        self.assertFalse(offline_blk["available"])
        self.assertEqual(offline_blk["status"], "offline_blocked")
        self.assertNotIn("g_secret", offline_blk["message"])

        missing = ping_provider("elevenlabs")
        self.assertFalse(missing["available"])
        self.assertEqual(missing["status"], "missing_key")


if __name__ == "__main__":
    unittest.main()
