"""Check an actual converter package against the pinned public contract."""

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import zipfile

upstream = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    report = Path(tmp) / "review.json"
    archive = Path(tmp) / "draft.zip"
    cli = [sys.executable, "mozaik.py"]
    source = "examples/shop-door.moz"
    subprocess.run(cli + ["review", source, "--output", report], check=True)
    data = json.loads(report.read_text())
    subprocess.run(
        cli
        + [
            "pack",
            source,
            "--review-id",
            data["reviewId"],
            "--select",
            data["products"][0]["id"],
            "--output",
            archive,
        ],
        check=True,
    )
    with zipfile.ZipFile(archive) as z:
        manifest = z.read("library.json")
    js = """
    const fs=require('fs'),Ajv=require('ajv');
    const read=n=>JSON.parse(fs.readFileSync('schemas/v1/'+n+'.json'));
    const ajv=new Ajv({strict:false});ajv.addSchema(read('types'));
    const validate=ajv.compile(read('package'));
    if(!validate(JSON.parse(fs.readFileSync(0))))throw Error(JSON.stringify(validate.errors));
    """
    subprocess.run(["node", "-e", js], input=manifest, cwd=upstream, check=True)

    source = "examples/corner-bottom.moz"
    stock = Path(tmp) / "stock.json"
    stock.write_text('{"Bottom": 0.75}')
    review = Path(tmp) / "bottom-review.json"
    part = Path(tmp) / "bottom.json"
    subprocess.run(
        cli + ["review", source, "--stock", stock, "--output", review], check=True
    )
    data = json.loads(review.read_text())
    subprocess.run(
        cli
        + [
            "bottom",
            source,
            "--stock",
            stock,
            "--select",
            data["products"][0]["id"],
            "--review-id",
            data["reviewId"],
            "--part-index",
            "0",
            "--grain",
            "length",
            "--material",
            "Example plywood",
            "--corner",
            "radius",
            "--output",
            part,
        ],
        check=True,
    )
    subprocess.run(
        ["node", "-e", js.replace("read('package')", "read('fabricatedComponent')")],
        input=part.read_bytes(),
        cwd=upstream,
        check=True,
    )

    source = "examples/workshop-corner.moz"
    stock.write_text(
        json.dumps(
            {k: 0.7 for k in ("Bottom", "AdjustableShelf", "Door", "UEnd", "UBack")}
        )
    )
    review = Path(tmp) / "corner-review.json"
    archive = Path(tmp) / "corner.zip"
    options = ["--stock", stock, "--cabinet-corner", "radius"]
    subprocess.run(cli + ["review", source, *options, "--output", review], check=True)
    data = json.loads(review.read_text())
    subprocess.run(
        cli
        + [
            "pack",
            source,
            *options,
            "--select",
            data["products"][0]["id"],
            "--review-id",
            data["reviewId"],
            "--output",
            archive,
        ],
        check=True,
    )
    with zipfile.ZipFile(archive) as z:
        manifest = z.read("library.json")
    js = """
    import fs from 'node:fs';
    import Ajv from 'ajv';
    import {fittedStockTypes} from './proposals/fitted-stock/types.js';
    const read=path=>JSON.parse(fs.readFileSync(path));
    const types=fittedStockTypes(read('schemas/v1/types.json'),read('proposals/fitted-stock/schema.json'));
    const ajv=new Ajv({strict:false}); ajv.addSchema(types);
    const validate=ajv.compile(read('schemas/v1/package.json'));
    if(!validate(read(0))) throw Error(JSON.stringify(validate.errors));
    """
    subprocess.run(
        ["node", "--input-type=module", "-e", js],
        input=manifest,
        cwd=upstream,
        check=True,
    )
