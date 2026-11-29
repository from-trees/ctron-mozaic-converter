"""Local Mozaik XML product reader and CTRON v1 draft package writer."""

from bottoms import bottom_profile, component
from corners import corner_parts
from openings import front_tree

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

SPEC = "6b28f97b6202028a5ff94deca2b2c13e0f5f1065"
LIMIT = 16 * 1024 * 1024
CATEGORY = {"1": "base", "2": "wall-cabinet", "3": "tall"}
# Stock roles with measured, axis-aligned panel placements in the reference library.
ROLES = {
    "uend": "carcass",
    "fend": "carcass",
    "bottom": "carcass",
    "top": "carcass",
    "uback": "panel",
    "fback": "panel",
    "stretcher": "panel",
    "doorpanel": "panel",
    "adjustableshelf": "shelf",
    "fixedshelf": "shelf",
    "door": "door",
    "drawer": "drawer",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False
    ).encode()


def inches(value):
    n = float(value) / 25.4
    if not math.isfinite(n):
        raise ValueError("Non-finite dimension")
    return n


def files(path):
    """Read product/parameter records only; model assets are inventoried by path."""
    blobs = {}
    names = set()
    total = 0

    def member(name, size, read):
        nonlocal total
        key = name.replace("\\", "/").casefold()
        if key in names:
            raise ValueError("Ambiguous duplicate library member: " + name)
        names.add(key)
        if not (key.endswith(".moz") or PurePosixPath(key).name == "parameters.dat"):
            return
        total += size
        if size > LIMIT or total > 8 * LIMIT:
            raise ValueError("Library exceeds supported product data size")
        blobs[name] = read()

    if path.is_dir():
        for p in sorted(path.rglob("*")):
            if p.is_file() and not p.is_symlink():
                member(p.relative_to(path).as_posix(), p.stat().st_size, p.read_bytes)
    elif path.suffix.lower() == ".moz":
        member(path.name, path.stat().st_size, path.read_bytes)
    else:
        with zipfile.ZipFile(path) as z:
            if len(z.infolist()) > 20000:
                raise ValueError("Too many library members")
            for info in z.infolist():
                if not info.is_dir():
                    member(info.filename, info.file_size, lambda: z.read(info))
    return blobs, names


def parameters(data):
    if not data:
        return {}
    lines = data.decode("cp1252").splitlines()
    if len(lines) < 7 or lines[:2] != ["5", "0"] or lines[2] not in {"9", "12"}:
        return {}
    start = 6 + 2 * int(lines[5])
    count = int(lines[start])
    if count < 0 or len(lines) != start + 1 + 17 * count:
        return {}
    return {lines[i].casefold(): lines[i + 2] for i in range(start + 1, len(lines), 17)}


def panel(p, thickness, serial):
    """Mozaik L/W axes start at +X/+Y; A1 is pitch and A2 yaw in these products."""
    l, w = inches(p.get("L")), inches(p.get("W"))
    if min(l, w, thickness) <= 0:
        raise ValueError("Invalid blank dimensions")
    a, b, c = [float(p.get(k, "0")) for k in ("A1", "A2", "A3")]
    if c or any(not math.isfinite(v) or v % 90 for v in (a, b)):
        raise ValueError("Unsupported panel rotation")
    a, b = math.radians(a), math.radians(b)
    co, si, cb, sb = [
        round(x) for x in (math.cos(a), math.sin(a), math.cos(b), math.sin(b))
    ]
    origin = [inches(p.get(k, "0")) for k in "XYZ"]
    points = []
    for u in (0, l):
        for v in (0, w):
            for t in (0, thickness):
                x, z = co * u + si * t, -si * u + co * t
                points.append(
                    (
                        origin[0] + cb * x - sb * v,
                        origin[2] + z,
                        origin[1] + sb * x + cb * v,
                    )
                )
    mins = list(map(min, zip(*points)))
    maxs = list(map(max, zip(*points)))
    sizes = [round(v - u, 8) for u, v in zip(mins, maxs)]
    if (
        mins[1] < -1e-7
        or min(sizes) <= 0
        or max(sizes) > 1000
        or max(map(abs, mins)) > 1000
    ):
        raise ValueError("Blank falls outside supported native part bounds")
    mins[1] = max(0, mins[1])
    return dict(
        id=f"part-{serial}",
        name=p.get("Name", "").strip() or p.get("Type"),
        kind=ROLES[p.get("Type").casefold()],
        **dict(zip(("x", "y", "z"), mins)),
        **dict(zip(("width", "height", "depth"), sizes)),
    )


def inspect_product(name, raw, blobs, names, stock, cabinet_corner=None):
    sha = digest(raw)
    entry = {
        "path": name,
        "sha256": sha,
        "id": digest(encoded([name, sha]))[:24],
        "diagnostics": [],
    }

    def note(status, path, message):
        entry["diagnostics"].append(dict(status=status, path=path, message=message))

    header = raw.splitlines()[:3]
    if header not in (
        [b"2", b"9", b"Mozaik Product Properties File"],
        [b"2", b"11", b"Mozaik Product Properties File"],
    ):
        raise ValueError("Unrecognized Mozaik product header")
    xml = raw.split(b"\n", 3)[3]
    xml = xml.decode("utf-8")
    if "<!" in xml or "\x00" in xml:
        raise ValueError("Unsupported XML declaration")
    r = ET.fromstring(xml)
    if r.tag != "Product":
        raise ValueError("Expected a Mozaik Product")
    entry.update(
        name=r.get("ProdName") or PurePosixPath(name).stem,
        sourceLibrary=r.get("SourceLib"),
        sourceId=r.get("UniqueID"),
        format=header[1].decode(),
    )
    dims = {k.lower(): inches(r.get(k)) for k in ("Width", "Height", "Depth")}
    entry["dimensionsInches"] = dims
    entry["sourceUnit"] = "mm"
    entry["stretch"] = {k: r.get(k + "Stretch") for k in "WHD"}
    note("exact", "Product", "Envelope converted from millimetres to inches.")
    libdir = PurePosixPath(name).parent
    if libdir.name.casefold() == "products":
        libdir = libdir.parent
    param_key = (libdir / "parameters.dat").as_posix().casefold()
    param_file = next((k for k in blobs if k.casefold() == param_key), None)
    data = blobs.get(param_file)
    parms = parameters(data)
    entry["parameterFile"] = {
        "path": param_file,
        "sha256": digest(data) if data else None,
        "recognizedParameters": len(parms),
    }
    local = {
        p.get("Name", "").casefold(): p.get("Value")
        for p in r.findall("./CabProdParms/CabProdParm")
    }
    entry["productParameters"] = local
    parms.update(local)
    if not data:
        note(
            "unresolved", "parameters.dat", "Source construction defaults unavailable."
        )
    elif not entry["parameterFile"]["recognizedParameters"]:
        note("unsupported", "parameters.dat", "Unrecognized parameter layout.")
    model = r.get("SketchUpFile")
    if model:
        located = (PurePosixPath(name).parent / model).as_posix().casefold() in names
        note(
            "unsupported" if located else "unresolved",
            "Product/@SketchUpFile",
            model
            + (
                " present; SketchUp geometry omitted."
                if located
                else " missing from source."
            ),
        )
    t = r.find("ProductType")
    cat = (
        CATEGORY.get(t.get("SubType"))
        if t is not None and t.get("Type") == "3"
        else None
    )
    doors = [
        d
        for d in r.findall("./ProductDoors/ProductDoor")
        if d.get("IsDrawerFront", "False") == "False"
    ]
    drawers = r.findall("./ProductDrawers/ProductDrawer")
    pieces = r.findall("./CabProdParts/CabProdPart")
    entry["sourceParts"] = [
        {
            "type": p.get("Type"),
            "name": p.get("Name"),
            "quantity": p.get("Quan"),
            "blankMM": [p.get("L"), p.get("W")],
            "equations": {k: v for k, v in p.attrib.items() if k.endswith("_EQ") and v},
        }
        for p in pieces
    ]
    entry["doorHardware"] = [
        {
            k: d.get(k)
            for k in ("HingeType", "HingeEdge", "HingeCenterLines", "DoorStyle")
        }
        for d in doors
    ]
    entry["drawerHardware"] = [
        {k: d.get(k) for k in ("DrawerBoxStyle", "IsMetal", "IsTray")} for d in drawers
    ]
    entry["fasteners"] = [dict(e.attrib) for e in r.findall("./JointFastenerCounts/*")]

    def operation_record(node):
        value = {"kind": node.tag, "attributes": dict(node.attrib)}
        if len(node):
            value["children"] = [operation_record(child) for child in node]
        return value

    for summary, p in zip(entry["sourceParts"], pieces):
        summary["pose"] = {
            k: p.get(k) for k in ("X", "Y", "Z", "A1", "A2", "A3", "Face")
        }
        shape = p.find("PartShapeXml")
        if shape is not None:
            summary["outline"] = operation_record(shape)
            if (p.get("Type") or "").casefold() == "bottom" and len(shape) != 4:
                try:
                    summary["bottomProfile"] = bottom_profile(p)
                    if summary["bottomProfile"]["insideCorner"] != "sharp":
                        note(
                            "unresolved",
                            "Bottom/PartShapeXml",
                            "Confirm the inside corner treatment against the source drawing before component export.",
                        )
                except (ValueError, TypeError) as err:
                    note("unsupported", "Bottom/PartShapeXml", str(err))

    entry["partOperations"] = [
        {
            "partIndex": i,
            "name": part.get("Name"),
            "operations": [
                operation_record(op) for op in part.findall("./PartOpsXml/*")
            ],
        }
        for i, part in enumerate(pieces)
        if part.findall("./PartOpsXml/*")
    ]
    entry["operations"] = dict(
        collections.Counter(e.tag for p in pieces for e in p.findall("./PartOpsXml/*"))
    )
    entry["materialOverrides"] = {
        k: v
        for k, v in r.attrib.items()
        if k.endswith("OR") and v and not k.startswith("GuideORSpacer")
    }
    if entry["operations"]:
        note(
            "unsupported",
            "CabProdParts/PartOpsXml",
            "Source machining omitted; inspect operation counts before fabricating.",
        )
    if any(p["equations"] for p in entry["sourceParts"]) or local:
        note(
            "approximate",
            "CabProdParms",
            "Snapshot sizes retained. Native resize rules replace source equations.",
        )
    if doors or drawers or entry["fasteners"]:
        note(
            "unresolved",
            "Product/hardware",
            "Reconcile the listed source fittings, joint fasteners and drilling in the destination catalog.",
        )
    if (
        not 0 < len(entry["name"].strip()) <= 100
        or not cat
        or r.get("UseSUModel") == "1"
        or r.get("NoParts") == "True"
        or any(v < 0.0625 or v > 1000 for v in dims.values())
    ):
        note(
            "unsupported",
            "ProductType",
            "Requires a rectangular, editable cabinet without a model-driven exterior.",
        )
        return entry
    if any(r.get(k + "Stretch") != "True" for k in "WHD"):
        note(
            "unsupported",
            "Product/@Stretch",
            "Source has a fixed or unspecified stretch axis; excluded.",
        )
        return entry
    reveal = inches(parms["flrevm"]) if "flrevm" in parms else 0
    if not 0.0625 <= reveal <= 1:
        reveal = 0.125
        note(
            "approximate", "reveal", "Using 1/8 inch destination reveal for this draft."
        )
    else:
        note(
            "approximate",
            "reveal",
            "Frameless middle reveal applied as the single native reveal.",
        )
    if r.get("IsRectShape") != "True":
        try:
            if cat != "base" or r.get("IsRectShape") != "False":
                raise ValueError("Unknown nonrectangular cabinet shape")
            fitted = corner_parts(r, pieces, doors, stock, cabinet_corner)
        except (TypeError, ValueError) as exc:
            note("unsupported", "Corner assembly", str(exc))
            return entry
        entry["fittedStockSpec"] = "b3991f329723a75dedfb8afc60e8ac6782cd1c6b"
        entry["cornerTreatment"] = cabinet_corner
        entry["candidate"] = dict(
            version=1,
            id="moz-" + entry["id"],
            name=entry["name"],
            root=dict(id="interior", type="section", sectionType="open"),
            parts=fitted,
            envelopeDatum="installed",
            cabinetCategory=cat,
            reveal=reveal,
            constructionProfile=dict(hingeSystem="unresolved"),
            **dims,
        )
        note(
            "approximate",
            "Corner assembly",
            f"Closed fitted stock with {cabinet_corner} inside corners. Native resize anchors preserve returns and divide paired fronts. Confirm source equations, hinge motion, banding and toolpaths. Purchased channels use supplier installation envelopes.",
        )
        return entry
    try:
        root = front_tree(r, doors, drawers)
    except ValueError as error:
        note("unsupported", "FrontFace", str(error))
        return entry
    if root["type"] == "division" or root.get("sectionType") == "open":
        note(
            "approximate",
            "FrontFace",
            "Opening proportions follow native weighted resizing. Unfaced spans do not specify appliance support, ventilation or clearance.",
        )
    definition = dict(
        version=1,
        id="moz-" + entry["id"],
        name=entry["name"],
        root=root,
        reveal=reveal,
        cabinetCategory=cat,
        **dims,
    )
    profile = {}
    if doors:
        profile["hingeSystem"] = "unresolved"
    if drawers:
        profile["drawerSlide"] = "unresolved"
    stretcher = inches(parms.get("stretcherw", "0"))
    if 0 < stretcher <= 12:
        profile["stretcherWidth"] = stretcher
    definition["constructionProfile"] = profile
    note(
        "exact",
        "Product/sections",
        "Cabinet category and leaf or drawer count retained.",
    )
    if r.find("ProductInterior") is not None or r.find("FrontFace") is not None:
        note(
            "approximate",
            "FrontFace/ProductInterior",
            "Interior trays and individual front gaps need review against the translated opening layout.",
        )
    if any(
        float(r.get(k) or 0) for k in ("minW", "minH", "minD", "MaxW", "MaxH", "MaxD")
    ):
        note(
            "unsupported",
            "Product/stretch limits",
            "Source dimension limits are recorded for review; native editing does not enforce them.",
        )
    entry["limitsMM"] = {
        k: r.get(k) for k in ("minW", "minH", "minD", "MaxW", "MaxH", "MaxD")
    }
    note(
        "unresolved",
        "Materials",
        "Destination materials, stock and rates apply. Source cost fields omitted.",
    )
    if stock and root["type"] != "division" and root.get("sectionType") != "open":
        parts = []
        for i, p in enumerate(pieces):
            role = (p.get("Type") or "").casefold()
            pose = tuple(float(p.get(k, "0")) % 360 for k in ("A1", "A2", "A3"))
            supported = {
                "uend": {(270, 0, 0), (270, 180, 0)},
                "bottom": {(0, 0, 0)},
                "uback": {(270, 90, 0)},
                "adjustableshelf": {(180, 0, 0)},
                "door": {(270, 90, 0)},
            }
            shape = p.find("PartShapeXml")
            if role == "bottom" and shape is not None and len(shape) != 4:
                parts = []
                note(
                    "unsupported",
                    f"CabProdParts/{i}",
                    "Shaped bottom cannot be included as a rectangular blank.",
                )
                break
            if role in {"stretcher", "doorpanel"} and pose not in supported.get(
                role, set()
            ):
                note(
                    "unsupported",
                    f"CabProdParts/{i}",
                    "Special rail omitted; verify its dimensions and machining from the source.",
                )
                continue
            if (
                pose not in supported.get(role, set())
                or role not in ROLES
                or role not in stock
                or p.get("Quan") != "1"
            ):
                parts = []
                note(
                    "unsupported",
                    f"CabProdParts/{i}",
                    "Unmapped stock, orientation or quantity; explicit part conversion unavailable.",
                )
                break
            try:
                part = panel(p, stock[role], i)
            except (ValueError, TypeError) as error:
                parts = []
                note("unsupported", f"CabProdParts/{i}", str(error))
                break
            if (
                part["x"] < -0.001
                or part["x"] + part["width"] > dims["width"] + 0.001
                or part["y"] + part["height"] > dims["height"] + 0.001
            ):
                parts = []
                note(
                    "unsupported",
                    f"CabProdParts/{i}",
                    "Projected member exceeds the verified cabinet envelope.",
                )
                break
            if part["kind"] == "door":
                leaf = next(
                    (d for d in doors if abs(inches(d.get("X")) - part["x"]) < 0.01),
                    None,
                )
                if leaf is not None and leaf.get("HingeEdge") in ("Left", "Right"):
                    part["door"] = {
                        "mechanism": "hinged",
                        "side": leaf.get("HingeEdge").lower(),
                        "travel": part["width"],
                        "slatSize": 1,
                    }
            parts.append(part)
        if parts and (
            len(pieces) == len(parts)
            or (
                sum(p["kind"] == "carcass" for p in parts) >= 3
                and sum(p["kind"] == "door" for p in parts) == len(doors)
                and not drawers
            )
        ):
            definition["parts"] = parts
            note(
                "approximate",
                "parts",
                "Rectangular placed blanks use the supplied destination thicknesses. Cut profiles and hole operations remain in review.",
            )
    if "parts" not in definition:
        note(
            "approximate",
            "parts",
            "Opening layout only. Destination construction generates stock, fronts and interiors.",
        )
    entry["candidate"] = definition
    return entry


def inspect(path, stock, cabinet_corner=None):
    blobs, names = files(path)
    products = []
    for name, raw in sorted(blobs.items()):
        if not name.lower().endswith(".moz"):
            continue
        try:
            products.append(
                inspect_product(name, raw, blobs, names, stock, cabinet_corner)
            )
        except (ValueError, TypeError, ET.ParseError, IndexError) as err:
            products.append(
                {
                    "path": name,
                    "sha256": digest(raw),
                    "diagnostics": [
                        {
                            "status": "unsupported",
                            "path": "Product",
                            "message": str(err),
                        }
                    ],
                }
            )
    if not products:
        raise ValueError("No .moz products found")
    return {
        "adapterVersion": 1,
        "specCommit": SPEC,
        "stockThicknessInches": stock,
        "products": products,
    }


def package(report, ids):
    by_id = {p["id"]: p for p in report["products"] if "candidate" in p}
    if (
        not ids
        or len(set(ids)) != len(ids)
        or len(ids) > 100
        or any(i not in by_id for i in ids)
    ):
        raise ValueError("Select 1–100 unique eligible product IDs from the review")
    entries = []
    for i in ids:
        p = by_id[i]
        mode = (
            f"Fitted corner assembly ({p.get('cornerTreatment')} inside corners); closed leaves; confirm fittings and machining"
            if any(part.get("fittedStock") for part in p["candidate"].get("parts", []))
            else (
                "Explicit rectangular blanks"
                if "parts" in p["candidate"]
                else "Opening layout only"
            )
        )
        hardware = sorted(
            {
                str(h[k])
                for h in p["drawerHardware"] + p["doorHardware"]
                for k in ("DrawerBoxStyle", "HingeType")
                if h.get(k)
            }
        )
        description = (
            mode
            + ". Review stock, fittings and joints. Source machining omitted: "
            + str(sum(p["operations"].values()))
            + " operations. Source hardware: "
            + (", ".join(hardware)[:240] or "inspect report")
            + ". Source equations and toolpaths are not executable. Compatibility report "
            + digest(encoded(report))
            + "."
        )
        entries.append(
            {
                "name": p["name"],
                "description": description,
                "tags": ["Mozaik", "review-required"],
                "provenance": {"id": "mozaik:" + p["sha256"], "revision": None},
                "definition": p["candidate"],
            }
        )
    return {
        "format": "cabinitron-construction-library",
        "version": 1,
        "units": "in",
        "entries": entries,
        "dependencies": [],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["review", "pack", "bottom"])
    ap.add_argument("source", type=Path)
    ap.add_argument(
        "--stock",
        type=Path,
        help="JSON map of source part types to destination thicknesses in inches",
    )
    ap.add_argument("--review-id")
    ap.add_argument("--select", action="append", default=[])
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument(
        "--part-index", type=int, help="Zero-based sourceParts index for bottom export"
    )
    ap.add_argument("--material", help="Destination sheet material for bottom export")
    ap.add_argument("--grain", choices=["length", "width"])
    ap.add_argument(
        "--corner",
        choices=["radius", "bevel"],
        help="Confirmed meaning of the source inside corner dimension",
    )
    ap.add_argument(
        "--cabinet-corner",
        choices=["radius", "bevel"],
        help="Reviewed inside corner treatment for a whole corner-cabinet draft",
    )
    args = ap.parse_args()
    stock = json.loads(args.stock.read_text()) if args.stock else {}
    if not isinstance(stock, dict) or any(
        type(v) not in (int, float) or not 0 < v <= 3 for v in stock.values()
    ):
        raise ValueError("Use positive inch thicknesses up to 3")
    report = inspect(
        args.source, {k.casefold(): v for k, v in stock.items()}, args.cabinet_corner
    )
    fingerprint = digest(encoded(report))
    if args.action == "review":
        with args.output.open("x") as f:
            json.dump(
                dict(reviewId=fingerprint, **report), f, indent=2, allow_nan=False
            )
    else:
        if args.review_id != fingerprint:
            raise ValueError(
                "Review this exact source and stock mapping first. Supply its reviewId."
            )
        if args.action == "bottom":
            products = [p for p in report["products"] if [p.get("id")] == args.select]
            if (
                len(products) != 1
                or args.part_index is None
                or not 0 <= args.part_index < len(products[0].get("sourceParts", []))
            ):
                raise ValueError(
                    "Select one reviewed product and a valid bottom part index"
                )
            part = products[0]["sourceParts"][args.part_index]
            thickness = report["stockThicknessInches"].get("bottom")
            if (
                "bottomProfile" not in part
                or not thickness
                or not args.material
                or not args.material.strip()
                or not args.grain
            ):
                raise ValueError(
                    "Requires a supported bottom profile, Bottom stock thickness, sheet material and grain direction"
                )
            result = component(
                products[0],
                args.part_index,
                thickness,
                args.material.strip(),
                args.grain,
                args.corner,
            )
            with args.output.open("x") as f:
                json.dump(result, f, indent=2, allow_nan=False)
            print(fingerprint)
            return
        manifest = encoded(package(report, args.select))
        if len(manifest) > 32 * 1024 * 1024 - 1024:
            raise ValueError("Select fewer entries")
        with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_STORED) as z:
            z.writestr("library.json", manifest)
    print(fingerprint)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        sys.exit(str(exc))
