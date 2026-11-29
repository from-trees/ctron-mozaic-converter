import copy
import unittest
from xml.etree import ElementTree as E
from openings import front_tree


def product():
    p = E.Element("Product")
    face = E.SubElement(p, "FrontFace")
    for parent, side, split, da, a, c, ca, cc in [
        (0, "N", "N", 200, "U", "U", 2, 0),
        (1, "A", "H", 80, "U", "P", 3, 0),
        (2, "A", "V", 30, "W", "O", 0, 0),
    ]:
        E.SubElement(
            face,
            "Section",
            ID=str(100 + len(face)),
            pParent=str(parent),
            ParentABC=side,
            Split=split,
            DA=str(da),
            DB="0",
            DX="120",
            DY="200",
            AoType=a,
            CoType=c,
            pAChild=str(ca),
            pCChild=str(cc),
        )
    doors = [
        E.Element("ProductDoor", FaceIdx="1", SectIdx="2", SectAC="C") for _ in range(2)
    ]
    drawers = [E.Element("ProductDrawer", FaceIdx="1", SectIdx="3", SectAC="A")]
    return p, doors, drawers


class OpeningTests(unittest.TestCase):
    def test_nested_axes_order_spans_and_pair(self):
        tree = front_tree(*product())
        self.assertEqual((tree["axis"], tree["weights"]), ("horizontal", [80, 120]))
        base, upper = tree["children"]
        self.assertEqual((base["axis"], base["weights"]), ("vertical", [30, 90]))
        drawer, opening = base["children"]
        self.assertEqual(drawer["properties"], {"drawerCount": 1})
        self.assertEqual(opening["sectionType"], "open")
        self.assertEqual(upper["properties"], {"doorCount": 2})

    def test_invalid_topology_and_conflicting_fronts(self):
        p, doors, drawers = product()
        for index, attr, value in [
            (0, "pAChild", "1"),
            (0, "pAChild", "12"),
            (1, "pParent", "3"),
            (2, "DA", "nan"),
            (2, "DA", "120"),
            (2, "AoType", "D"),
            (2, "DB", "1"),
        ]:
            invalid = copy.deepcopy(p)
            invalid.find("FrontFace")[index].set(attr, value)
            with self.subTest(attr=attr, value=value), self.assertRaises(ValueError):
                front_tree(invalid, doors, drawers)
        with self.assertRaises(ValueError):
            front_tree(
                p,
                doors
                + [E.Element("ProductDoor", FaceIdx="2", SectIdx="1", SectAC="A")],
                drawers,
            )
