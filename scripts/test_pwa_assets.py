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
            icon_path = ROOT / icon["src"].removeprefix("./")
            self.assertTrue(icon_path.is_file())
            with icon_path.open("rb") as image:
                header = image.read(24)
            self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
            width = int.from_bytes(header[16:20], "big")
            height = int.from_bytes(header[20:24], "big")
            expected = int(size.split("x")[0])
            self.assertEqual((width, height), (expected, expected))

    def test_unpriced_events_are_included_by_default(self):
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertRegex(
            page,
            r'<input type="checkbox" id="includeUnpriced" checked\s*/?>',
        )

    def test_service_worker_precaches_both_png_icons(self):
        service_worker = (ROOT / "sw.js").read_text(encoding="utf-8")
        self.assertIn("'./icon-192.png'", service_worker)
        self.assertIn("'./icon-512.png'", service_worker)


if __name__ == "__main__":
    unittest.main()
