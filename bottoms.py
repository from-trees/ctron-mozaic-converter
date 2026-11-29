"""Read six-vertex orthogonal bottom blanks in their local millimetre frame."""

import math


def finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Expected a finite bottom dimension")
    return number


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])


def bottom_profile(part):
    shape = part.find("PartShapeXml")
    if shape is None or shape.get("Type") != "0" or finite(shape.get("RotAng", 0)):
        raise ValueError("Unsupported bottom shape or rotation")
    if (
        any(finite(part.get(k, 0)) for k in ("A1", "A2", "A3", "Radius"))
        or part.get("Face") != "0"
    ):
        raise ValueError("Requires a horizontal, unrotated bottom on face zero")
    if part.get("Quan") != "1" or list(part.findall("./PartOpsXml/*")):
        raise ValueError("Requires one blank without separate machining operations")
    bounds = [finite(part.get(k)) for k in ("L", "W")]
    if not all(0 < n <= 25400 for n in bounds):
        raise ValueError("Invalid bottom blank")
    nodes = list(shape)
    if len(nodes) != 6 or any(n.tag != "ShapePoint" for n in nodes):
        raise ValueError("Requires six bottom outline points")
    points = []
    for node in nodes:
        xy = [finite(node.get(k)) for k in ("X", "Y")]
        # Source trigonometry can leave a few nanometres at a blank boundary.
        points.append(
            tuple(
                0 if abs(v) < 1e-5 else b if abs(v - b) < 1e-5 else v
                for v, b in zip(xy, bounds)
            )
        )
    for axis, bound in enumerate(bounds):
        values = sorted({p[axis] for p in points})
        if len(values) != 3 or values[0] != 0 or values[-1] != bound:
            raise ValueError("Bottom outline does not match its blank")
    if len(set(points)) != 6 or any(
        (a[0] == b[0]) == (a[1] == b[1])
        for a, b in zip(points, points[1:] + points[:1])
    ):
        raise ValueError("Requires an orthogonal L-shaped perimeter")
    turns = [cross(points[i - 1], p, points[(i + 1) % 6]) for i, p in enumerate(points)]
    if sum(t < 0 for t in turns) == 5:
        points.reverse()
        nodes.reverse()
        turns = [
            cross(points[i - 1], p, points[(i + 1) % 6]) for i, p in enumerate(points)
        ]
    if sum(t < 0 for t in turns) != 1 or sum(t > 0 for t in turns) != 5:
        raise ValueError("Invalid L-shaped perimeter")
    i = next(i for i, t in enumerate(turns) if t < 0)
    points = points[i:] + points[:i]
    nodes = nodes[i:] + nodes[:i]
    data = finite(nodes[0].get("Data"))
    if any(n.get("PtType") != "0" or finite(n.get("Data")) != 0 for n in nodes[1:]):
        raise ValueError("Unsupported outside corner treatment")
    if (nodes[0].get("PtType"), data) == ("0", 0):
        treatment = "sharp"
    elif nodes[0].get("PtType") == "1" and 0 < data < min(
        math.dist(points[0], points[j]) for j in (1, 5)
    ):
        treatment = "confirm-radius-or-bevel"
    else:
        raise ValueError("Unsupported inside corner treatment")
    return dict(
        pointsMM=points,
        blankMM=bounds,
        originMM=[finite(part.get(k)) for k in "XYZ"],
        insideCorner=treatment,
        cornerDataMM=data,
    )


def treated_contour(profile, treatment):
    points = profile["pointsMM"]
    if profile["insideCorner"] == "sharp":
        if treatment:
            raise ValueError("The source specifies a sharp corner")
        contour = points
    else:
        if treatment not in ("radius", "bevel"):
            raise ValueError(
                "Confirm the inside corner from a source drawing with --corner radius or bevel"
            )
        x, y = points[0]
        d = profile["cornerDataMM"]

        def direction(p):
            length = math.dist(p, (x, y))
            return ((p[0] - x) / length, (p[1] - y) / length)

        u, v = direction(points[-1]), direction(points[1])
        # An inside fillet is tangent to both straight edges. The maximum
        # chord error is 0.05 mm; a bevel connects the same endpoints directly.
        steps = (
            1
            if treatment == "bevel"
            else max(
                1, math.ceil((math.pi / 2) / (2 * math.acos(1 - min(0.05 / d, 1))))
            )
        )
        contour = []
        for i in range(steps + 1):
            angle = i * math.pi / (2 * steps)
            a, b = d * (1 - math.sin(angle)), d * (1 - math.cos(angle))
            contour.append([x + a * u[0] + b * v[0], y + a * u[1] + b * v[1]])
        contour += points[1:]
    return contour


def component(product, index, thickness, material, grain, treatment):
    part = product["sourceParts"][index]
    profile = part["bottomProfile"]
    contour = treated_contour(profile, treatment)
    # Fan from the outside corner opposite the notch, inside both legs.
    pivot = len(contour) - 3
    loop = contour[pivot:] + contour[:pivot]
    n = len(loop)
    vertices = [[x / 25.4, y / 25.4, z] for z in (0, thickness) for x, y in loop]
    faces = []
    for j in range(1, n - 1):
        faces.extend(([0, j + 1, j], [n, n + j, n + j + 1]))
    faces.extend([j, (j + 1) % n, (j + 1) % n + n, j + n] for j in range(n))
    cabinet = "moz-" + product["id"]
    part_id = f"part-{index}"
    return dict(
        id=cabinet + "-" + part_id,
        assemblyId=cabinet,
        source=dict(cabinetId=cabinet, partId=part_id),
        name=part["name"] or "Bottom",
        material=material,
        grainAxis=0 if grain == "length" else 1,
        thicknessAxis=2,
        stockType="sheet",
        pockets=[],
        origin=[v / 25.4 for v in profile["originMM"]],
        size=[v / 25.4 for v in profile["blankMM"]] + [thickness],
        mesh=dict(vertices=vertices, faces=faces),
    )
