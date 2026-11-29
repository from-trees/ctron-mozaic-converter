import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
import mozaik

SOURCE = Path(__file__).resolve().parents[1] / "examples/shop-door.moz"


class ConverterTests(unittest.TestCase):
    def test_supported_panel_and_handedness(self):
        r = mozaik.inspect(SOURCE, {"door": 18 / 25.4})
        p = r["products"][0]
        self.assertEqual(p["operations"], {"OperationHole": 1})
        d = p["candidate"]
        leaf = d["parts"][0]
        self.assertAlmostEqual(d["width"], 450 / 25.4)
        self.assertAlmostEqual(leaf["x"], 0)
        self.assertAlmostEqual(leaf["height"], 700 / 25.4)
        self.assertAlmostEqual(leaf["y"], 140 / 25.4)
        self.assertEqual(leaf["door"]["side"], "left")
        self.assertEqual(d["constructionProfile"]["hingeSystem"], "unresolved")
        self.assertEqual(p["sourceId"], "EXAMPLE")

    def test_layout_fallback_and_blocked_categories(self):
        p = mozaik.inspect(SOURCE, {})["products"][0]
        self.assertNotIn("parts", p["candidate"])
        raw = SOURCE.read_bytes().replace(b'Type="3" SubType', b'Type="7" SubType')
        x = mozaik.inspect_product("item.moz", raw, {}, set(), {})
        self.assertNotIn("candidate", x)
        self.assertRaises(ValueError, mozaik.package, {"products": [x]}, [x["id"]])

    def test_review_is_bound_to_source_and_stock(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            cli = [sys.executable, "mozaik.py"]
            subprocess.run(
                cli + ["review", str(SOURCE), "--output", str(out / "report")],
                check=True,
                capture_output=True,
            )
            r = json.loads((out / "report").read_text())
            args = [
                "pack",
                str(SOURCE),
                "--select",
                r["products"][0]["id"],
                "--output",
                str(out / "pkg"),
            ]
            self.assertNotEqual(
                subprocess.run(
                    cli + args + ["--review-id", "stale"], capture_output=True
                ).returncode,
                0,
            )
            self.assertFalse((out / "pkg").exists())
            subprocess.run(
                cli + args + ["--review-id", r["reviewId"]],
                check=True,
                capture_output=True,
            )
            with zipfile.ZipFile(out / "pkg") as z:
                p = json.loads(z.read("library.json"))
                self.assertEqual(
                    p["entries"][0]["provenance"]["id"],
                    "mozaik:" + r["products"][0]["sha256"],
                )
                self.assertIn(r["reviewId"], p["entries"][0]["description"])

    def test_unknown_files_and_malformed_headers(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "library.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("Products/bad.moz", b"unknown format")
                z.writestr("Models/unrelated.skp", b"not interpreted")
            r = mozaik.inspect(p, {})
            self.assertEqual(len(r["products"]), 1)
            self.assertEqual(
                r["products"][0]["diagnostics"][0]["status"], "unsupported"
            )
