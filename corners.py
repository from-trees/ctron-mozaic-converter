"""Convert orthogonal, two-face corner cabinets to individually fitted stock."""

from collections import Counter
import math
from bottoms import finite, treated_contour, cross

FIELDS = ("width", "depth", "height")
ROLES = {
    "bottom",
    "adjustableshelf",
    "uend",
    "uback",
    "nailer",
    "door",
    "doorpanel",
    "metal",
}


def rotated(point, part):
    p = list(point)
    for i in (1, 2, 3):
        angle = finite(part.get(f"A{i}", 0)) % 360
        if angle == 0:
            continue
        axis = part.get(f"R{i}")
        if angle % 90 or axis not in ("X", "Y", "Z"):
            raise ValueError("Unsupported corner stock rotation")
        j = "XYZ".index(axis)
        a, b = (j + 1) % 3, (j + 2) % 3
        for _ in range(int(angle // 90)):
            p[a], p[b] = -p[b], p[a]
    return p


def ring_of(part, treatment):
    shape = part.find("PartShapeXml")
    if shape is None or finite(shape.get("RotAng", 0)) or not 3 <= len(shape) <= 128:
        raise ValueError("Unsupported corner part perimeter")
    bounds = [finite(part.get(k)) for k in ("L", "W")]
    points = []
    marked = []
    for i, p in enumerate(shape):
        if p.tag != "ShapePoint":
            raise ValueError("Unsupported contour record")
        xy = [finite(p.get(k)) for k in ("X", "Y")]
        points.append(
            [
                0 if abs(v) < 0.001 else b if abs(v - b) < 0.001 else v
                for v, b in zip(xy, bounds)
            ]
        )
        if p.get("PtType") == "0" and finite(p.get("Data")) == 0:
            continue
        if p.get("PtType") != "1":
            raise ValueError("Unknown corner point treatment")
        marked.append((i, finite(p.get("Data"))))
    if marked:
        if len(marked) != 1 or len(points) != 6:
            raise ValueError("Unsupported treated profile")
        i, d = marked[0]
        points = points[i:] + points[:i]
        a, p, b = points[-1], points[0], points[1]
        area = sum(
            q[0] * r[1] - r[0] * q[1] for q, r in zip(points, points[1:] + points[:1])
        )
        if (
            cross(a, p, b) * area >= 0
            or (a[0] - p[0]) * (b[0] - p[0]) + (a[1] - p[1]) * (b[1] - p[1]) != 0
            or not 0 < d < min(math.dist(a, p), math.dist(b, p))
        ):
            raise ValueError("Expected an orthogonal inside corner")
        if treatment not in ("radius", "bevel"):
            raise ValueError(
                "Review the inside corner with --cabinet-corner radius or bevel"
            )
        points = treated_contour(
            dict(
                pointsMM=points, insideCorner="confirm-radius-or-bevel", cornerDataMM=d
            ),
            treatment,
        )
    # Zero-height toe reliefs in some variants collapse two source vertices.
    clean = []
    for point in points:
        if not clean or math.dist(point, clean[-1]) > 0.001:
            clean.append(point)
    if len(clean) > 1 and math.dist(clean[0], clean[-1]) <= 0.001:
        clean.pop()
    if len(clean) < 3:
        raise ValueError("Degenerate corner stock outline")
    return clean


def stock_geometry(part, stock, treatment):
    role = part.get("Type", "").casefold()
    if role not in ROLES or part.get("Quan") != "1":
        raise ValueError("Unsupported corner stock role or quantity")
    origin = [finite(part.get(k)) for k in "XYZ"]
    if role == "metal":
        # The supplier's Gola extrusion uses W along the run, L as height and SUPartD as depth.
        if part.get("SUPartName") != "Gola L Profile.skp" or part.get("Face") not in (
            "0",
            "2",
            "5",
        ):
            raise ValueError("Unrecognized purchased profile")
        run, height, t = [finite(part.get(k)) for k in ("W", "L", "SUPartD")]
        along_x = part.get("Face") == "0"
        if not along_x:
            origin[1] -= run
        width, depth = (run, t) if along_x else (t, run)
        ring = [[0, 0, 0], [width, 0, 0], [width, depth, 0], [0, depth, 0]]
        delta = [0, 0, height]
    else:
        thickness = stock.get(role)
        if not thickness:
            raise ValueError("Map destination stock thickness for " + role)
        points = ring_of(part, treatment)
        ring = [rotated([u, v, 0], part) for u, v in points]
        delta = rotated([0, 0, thickness * 25.4], part)
    world = [[a + b for a, b in zip(p, origin)] for p in ring]
    axis = next(i for i, val in enumerate(delta) if val)
    low = [min(p[i] for p in world) + min(0, delta[i]) for i in range(3)]
    high = [max(p[i] for p in world) + max(0, delta[i]) for i in range(3)]
    return world, axis, low, high


def corner_parts(root, pieces, doors, stock, treatment):
    top = root.findall("./TopShapeXml/ShapePoint")
    rolecounts = Counter(p.get("Type", "").casefold() for p in pieces)
    faces = Counter(p.get("FaceIdx") for p in doors)
    if (
        root.findall("./ProductDrawers/ProductDrawer")
        or len(top) != 6
        or rolecounts["bottom"] != 1
        or rolecounts["uend"] != 2
        or rolecounts["uback"] != 2
        or rolecounts["adjustableshelf"] != 1
        or rolecounts["door"] != len(doors)
        or set(faces) != {"1", "6"}
        or max(faces.values()) > 2
    ):
        raise ValueError(
            "Requires a two-face L-shaped cabinet with a measured bottom, shelf, ends, backs and door leaves"
        )
    size = [finite(root.get(k)) for k in ("Width", "Depth", "Height")]
    coords = [[finite(p.get(k)) for p in top] for k in ("X", "Y")]
    # Reference inside corner separates each changing face span from the constant return depth.
    cut = []
    for vals, bound in zip(coords, size):
        distinct = {round(v, 3) for v in vals}
        if len(distinct) != 3 or min(distinct) != 0 or max(distinct) != round(bound, 3):
            raise ValueError("Unsupported cabinet footprint")
        cut.append(sorted(distinct)[1])
    expected = {
        (cut[0], 0),
        (size[0], 0),
        (size[0], size[1]),
        (0, size[1]),
        (0, cut[1]),
        tuple(cut),
    }
    top_points = [tuple(round(coords[j][i], 3) for j in range(2)) for i in range(6)]
    if set(top_points) != expected or any(
        (a[0] == b[0]) == (a[1] == b[1])
        for a, b in zip(top_points, top_points[1:] + top_points[:1])
    ):
        raise ValueError("Unsupported corner orientation")

    def anchor(x, axis, role):
        if axis == 2:
            if role == "adjustableshelf":
                return 0.5
            return int(x > size[2] / 2)
        stations = [(0, 0), (cut[axis], 1), (size[axis], 1)]
        if role == "door" and faces[("6", "1")[axis]] == 2:
            stations.append((cut[axis] / 2, 0.5))
        return min(stations, key=lambda st: abs(st[0] - x))[1]

    remaining_doors = list(doors)
    parts = []
    for i, p in enumerate(pieces):
        role = p.get("Type").casefold()
        world, axis, low, high = stock_geometry(p, stock, treatment)
        if any(
            hi <= lo or lo < -0.01 or hi > limit + 0.01
            for lo, hi, limit in zip(low, high, size)
        ):
            raise ValueError(
                f"Placed {p.get('Name')} exceeds the source envelope; check stock thickness and pose"
            )
        start = [anchor(x, j, role) for j, x in enumerate(low)]
        end = [anchor(x, j, role) for j, x in enumerate(high)]
        plane = [j for j in range(3) if j != axis]
        outline = []
        for pt in world:
            outline.append(
                [round((pt[j] - low[j]) / 25.4, 9) for j in plane]
                + [anchor(pt[j], j, role) for j in plane]
            )
        fit = dict(axis=FIELDS[axis], start=start, end=end, outline=outline)
        if role == "door":
            # Face 6 runs along +X; face 1 is viewed along the other return and runs toward -Y.
            matches = [
                d
                for d in remaining_doors
                if d.get("FaceIdx") == ("1" if axis == 0 else "6")
                and axis in (0, 1)
                and abs(finite(d.get("Z")) - low[2]) < 0.01
                and abs(finite(d.get("H")) - (high[2] - low[2])) < 0.01
                and abs(finite(d.get("W")) - (high[1 - axis] - low[1 - axis])) < 0.01
                and abs(
                    finite(d.get("Y") if axis == 0 else d.get("X"))
                    - (high[1] if axis == 0 else low[0])
                )
                < 0.01
            ]
            if len(matches) != 1 or matches[0].get("HingeEdge") not in (
                "Left",
                "Right",
            ):
                raise ValueError(
                    "Cannot identify a unique door record for the fitted leaf"
                )
            door = matches[0]
            remaining_doors.remove(door)
            fit["leaf"] = {"hingeSide": door.get("HingeEdge").lower()}
            if door.get("HingeType"):
                fit["leaf"]["sourceHinge"] = door.get("HingeType")
        if role == "metal":
            fit["stockType"] = "hardware"
        parts.append(
            dict(
                id=f"part-{i}",
                kind="fitted-stock",
                name=p.get("Name", "").strip() or p.get("Type"),
                **dict(zip(("x", "z", "y"), (max(0, x) / 25.4 for x in low))),
                **dict(zip(FIELDS, ((b - a) / 25.4 for a, b in zip(low, high)))),
                fittedStock=fit,
            )
        )
    return parts
