import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProgressiveWebAppAssetsTests(unittest.TestCase):
    def test_manifest_declares_standard_png_icons(self):
        manifest = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
        icons = {icon.get("sizes"): icon for icon in manifest.get("icons", [])}
        self.assertIn("192x192", icons)
        self.assertIn("512x512", icons)
        for size in ("192x192", "512x512"):
            icon = icons[size]
            self.assertEqual(icon.get("type"), "image/png")
            self.assertTrue((ROOT / icon["src"].removeprefix("./")).is_file())

    def test_service_worker_precaches_both_png_icons(self):
        service_worker = (ROOT / "sw.js").read_text(encoding="utf-8")
        self.assertIn("'./icon-192.png'", service_worker)
        self.assertIn("'./icon-512.png'", service_worker)


if __name__ == "__main__":
    unittest.main()
