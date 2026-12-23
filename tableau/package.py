"""Create and verify a self-contained Tableau workbook from only the referenced CSVs."""
from __future__ import annotations

from pathlib import Path
import os
import shutil
import tempfile
import zipfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "BikeShare.twb"
TARGET = SOURCE.with_suffix(".twbx")
DATA = (HERE.parent / "data" / "processed").resolve()
ARCHIVE_FOLDER = "Data/processed"
ET.register_namespace("user", "http://www.tableausoftware.com/xml/user")


def build_package(source=SOURCE, target=TARGET):
    """Rewrite only the packaged copy. Verify ZIP data before replacing a prior build."""
    root = ET.parse(source).getroot()
    referenced = set()
    for internal in root.findall("./datasources/datasource/connection"):
        for con in internal.findall("./named-connections/named-connection/connection"):
            if con.get("class") != "textscan" or (source.parent / con.get("directory")).resolve() != DATA:
                raise ValueError("Only relative project CSVs are permitted in this package")
            con.set("directory", ARCHIVE_FOLDER)
        for rel in internal.findall("./relation/relation"):
            filename = rel.get("table").strip("[]").replace("#csv", ".csv")
            path = DATA / filename
            if not filename.endswith(".csv") or path.resolve().parent != DATA or not path.is_file():
                raise FileNotFoundError(f"Missing processed file for {rel.get('name')}. Run make data first.")
            referenced.add(filename)
    if len(referenced) != 7:
        raise ValueError(f"Expected exactly the seven dashboard sources, got {sorted(referenced)}")
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    with tempfile.NamedTemporaryFile(suffix=".tmp", dir=target.parent, delete=False) as f:
        candidate = Path(f.name)
    try:
        with zipfile.ZipFile(candidate, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=2) as out:
            out.writestr(zipfile.ZipInfo(source.name), xml, compress_type=zipfile.ZIP_DEFLATED)
            for filename in sorted(referenced):
                path = DATA / filename
                fileinfo = zipfile.ZipInfo(f"{ARCHIVE_FOLDER}/{filename}")
                fileinfo.file_size = path.stat().st_size
                fileinfo.compress_type = zipfile.ZIP_DEFLATED
                with path.open("rb") as r, out.open(fileinfo, "w") as w:
                    shutil.copyfileobj(r, w, length=2**20)
        with zipfile.ZipFile(candidate) as bundle:
            if bundle.testzip() is not None:
                raise ValueError("Corrupt Tableau package")
            packed = ET.fromstring(bundle.read(source.name))
            for con in packed.findall(".//connection[@class='textscan']"):
                if f"{con.get('directory')}/{con.get('filename')}" not in bundle.namelist():
                    raise ValueError("Unresolved packaged data connection")
            for filename in referenced:
                item = bundle.getinfo(f"{ARCHIVE_FOLDER}/{filename}")
                if item.file_size != (DATA / filename).stat().st_size:
                    raise ValueError(f"Wrong member size for {filename}")
        os.replace(candidate, target)
    finally:
        candidate.unlink(missing_ok=True)
    print(f"Tableau {target.name} checked, embedded TWB and {len(referenced)} CSVs, {target.stat().st_size:,} bytes")


if __name__ == "__main__":
    build_package()
