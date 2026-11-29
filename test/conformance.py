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
    cli = [sys.executable, "mozaic.py"]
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
