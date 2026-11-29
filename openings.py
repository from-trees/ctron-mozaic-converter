"""Translate one rectangular Mozaik FrontFace into CTRON's ordered section tree."""

from collections import defaultdict
from math import isfinite


def leaf(key, doors, drawers):
    if doors and not drawers and doors <= 2:
        kind, props = "doors", {"doorCount": doors}
    elif drawers and not doors and drawers <= 100:
        kind, props = "drawer-stack", {"drawerCount": drawers}
    elif not doors and not drawers:
        kind, props = "open", {}
    else:
        raise ValueError("Unsupported fronts in one opening")
    return {"id": key, "type": "section", "sectionType": kind, "properties": props}


def front_tree(product, doors, drawers):
    faces = product.findall("FrontFace")
    if not faces:
        if not doors and not drawers:
            raise ValueError("No face records to locate an open section")
        return leaf("opening", len(doors), len(drawers))
    if len(faces) != 1:
        raise ValueError("Multiple front faces require a corner mapping")
    rows = faces[0].findall("Section")
    if not 1 <= len(rows) <= 256:
        raise ValueError("Missing or oversized section tree")
    fronts = defaultdict(list)
    for item in [*doors, *drawers]:
        if item.get("FaceIdx") != "1":
            raise ValueError("Front belongs to another face")
        fronts[(int(item.get("SectIdx", "0")), item.get("SectAC"))].append(item.tag)
    visited = set()

    def visit(index, parent, side):
        if not 1 <= index <= len(rows) or index in visited:
            raise ValueError("Invalid or repeated section link")
        visited.add(index)
        row = rows[index - 1]  # child and product references are 1-based row indices
        if int(row.get("pParent", "-1")) != parent or row.get("ParentABC") != side:
            raise ValueError("Inconsistent section parent")
        split = row.get("Split")
        if split not in {"N", "V", "H"} or float(row.get("DB", "0")) != 0:
            raise ValueError("Unsupported section split or middle span")

        def branch(which):
            key = (index, which)
            child = int(row.get("p" + which + "Child", "0"))
            if child:
                if key in fronts:
                    raise ValueError("Section has both a child and assigned fronts")
                return visit(child, index, which)
            tags = fronts.pop(key, [])
            d, w = tags.count("ProductDoor"), tags.count("ProductDrawer")
            code = row.get(which + "oType")
            if not (
                (code in {"D", "P"} and 1 <= d <= 2 and not w)
                or (code == "W" and w and not d)
                or (code in {"N", "O"} and not tags)
            ):
                raise ValueError("Opening type disagrees with assigned product fronts")
            return leaf(f"face-{index}-{which}", d, w)

        if split == "N":
            if int(row.get("pCChild", "0")):
                raise ValueError("Unsplit section has a second child")
            return branch("A")
        span = float(row.get("DY" if split == "H" else "DX", "nan"))
        first = float(row.get("DA", "nan"))
        if not isfinite(span) or not 0 < first < span:
            raise ValueError("Invalid section spans")
        return {
            "type": "division",
            "id": f"split-{index}",
            "axis": "horizontal" if split == "H" else "vertical",
            "weights": [first, span - first],
            "children": [branch("A"), branch("C")],
        }

    root = visit(1, 0, "N")
    if fronts or len(visited) != len(rows):
        raise ValueError("Unassigned fronts or unreachable sections")
    return root
