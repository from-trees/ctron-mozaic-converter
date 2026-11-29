import math
from collections import Counter
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

from bottoms import bottom_profile, component, cross
import mozaic

SOURCE = Path(__file__).resolve().parents[1] / "examples/corner-bottom.moz"


class BottomTests(unittest.TestCase):
    def setUp(self):
        self.product = mozaic.inspect(SOURCE, {})["products"][0]
        self.part = ET.fromstring(SOURCE.read_bytes().split(b"\n", 3)[3]).find(
            ".//CabProdPart"
        )

    def test_profile_and_watertight_mesh(self):
        self.assertNotIn("candidate", self.product)
        for treatment, extra in [
            ("radius", 15**2 * (1 - math.pi / 4)),
            ("bevel", 15**2 / 2),
        ]:
            result = component(self.product, 0, 0.75, "Birch", "width", treatment)
            self.assertEqual(result["origin"], [v / 25.4 for v in [20, 25, 100]])
            self.assertEqual(result["grainAxis"], 1)
            mesh = result["mesh"]
            edges = Counter()
            area = 0
            for face in mesh["faces"]:
                pts = [mesh["vertices"][i] for i in face]
                if all(p[2] == 0.75 for p in pts):
                    triangle = cross(*pts) * 25.4**2 / 2
                    self.assertGreater(triangle, 0)
                    area += triangle
                edges.update(zip(face, face[1:] + face[:1]))
            self.assertTrue(
                all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
            )
            self.assertAlmostEqual(area, 960 * 800 - 400 * 300 + extra, delta=1)
        with self.assertRaises(ValueError):
            component(self.product, 0, 0.75, "Birch", "width", None)

    def test_reverse_and_mirror(self):
        shape = self.part.find("PartShapeXml")
        original = bottom_profile(self.part)
        shape[:] = list(reversed(shape))
        self.assertEqual(original, bottom_profile(self.part))
        for node in shape:
            node.set("X", str(960 - float(node.get("X"))))
        self.assertEqual(bottom_profile(self.part)["pointsMM"][0], (560, 300))

    def test_unrecognized_shapes_stay_in_review(self):
        node = self.part.find(".//ShapePoint")
        for attr, value in [
            ("Data", "500"),
            ("PtType", "3"),
            ("X", "nan"),
            ("Y", "-10"),
        ]:
            original = node.get(attr)
            node.set(attr, value)
            with self.assertRaises(ValueError):
                bottom_profile(self.part)
            node.set(attr, original)
        node.set("PtType", "0")
        node.set("Data", "0")
        self.assertEqual(bottom_profile(self.part)["insideCorner"], "sharp")
