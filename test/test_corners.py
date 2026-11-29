from pathlib import Path
import unittest
import mozaik

SOURCE = Path(__file__).resolve().parents[1] / "examples/workshop-corner.moz"
STOCK = {key: 0.7 for key in ("bottom", "adjustableshelf", "door", "uend", "uback")}


class CornerTests(unittest.TestCase):
    def test_complete_assembly_and_bindings(self):
        r = mozaik.inspect(SOURCE, STOCK, "radius")
        entry = r["products"][0]
        definition = mozaik.package(r, [entry["id"]])["entries"][0]["definition"]
        self.assertEqual(len(definition["parts"]), len(entry["sourceParts"]))
        bottom = definition["parts"][0]
        self.assertEqual(bottom["fittedStock"]["axis"], "height")
        self.assertEqual(bottom["fittedStock"]["start"], [0, 0, 0])
        self.assertEqual(bottom["fittedStock"]["end"], [1, 1, 0])
        self.assertGreater(len(bottom["fittedStock"]["outline"]), 6)
        doors = definition["parts"][-2:]
        self.assertEqual([p["fittedStock"]["axis"] for p in doors], ["width", "depth"])
        bevel = mozaik.inspect(SOURCE, STOCK, "bevel")["products"][0]
        self.assertEqual(
            len(bevel["candidate"]["parts"][0]["fittedStock"]["outline"]), 7
        )

    def test_incomplete_corner_is_excluded(self):
        for stock, treatment in [(STOCK, None), ({}, "radius")]:
            self.assertNotIn(
                "candidate", mozaik.inspect(SOURCE, stock, treatment)["products"][0]
            )
        raw = SOURCE.read_bytes().replace(b'Type="UBack"', b'Type="Unknown"')
        self.assertNotIn(
            "candidate",
            mozaik.inspect_product("x.moz", raw, {}, set(), STOCK, "radius"),
        )
