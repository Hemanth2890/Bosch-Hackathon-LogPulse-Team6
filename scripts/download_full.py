"""Download the FULL Loghub datasets used by LogPulse from Zenodo (record 8196385).

    python scripts/download_full.py                 # BGL + OpenStack (the two labelled ones)
    python scripts/download_full.py bgl linux       # pick systems
    python scripts/download_full.py --all           # all six

Sizes (compressed, approx.): BGL 58 MB (709 MB raw) · OpenStack 60 MB · Linux 0.3 MB ·
Android_v1 ~30 MB · OpenSSH ~8 MB · Proxifier 0.3 MB.
Files land in data/raw/full/<Name>/. After downloading, `python run_day1.py` uses them
automatically (source=auto); check the file names against `full_paths` in
configs/datasets.yaml and adjust if Zenodo's archive layout differs.
"""
from __future__ import annotations

import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://zenodo.org/records/8196385/files/{}?download=1"
FILES = {
    "bgl": ("BGL.zip", "BGL"),
    "openstack": ("OpenStack.tar.gz", "OpenStack"),
    "linux": ("Linux.tar.gz", "Linux"),
    "android": ("Android_v1.zip", "Android_v1"),
    "openssh": ("SSH.tar.gz", "OpenSSH"),
    "proxifier": ("Proxifier.tar.gz", "Proxifier"),
}


def _safe_extract(archive: Path, dest: Path) -> None:
    dest = dest.resolve()
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for m in z.namelist():
                if not (dest / m).resolve().is_relative_to(dest):
                    raise RuntimeError(f"unsafe path in archive: {m}")
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if not (dest / m.name).resolve().is_relative_to(dest) or m.issym() or m.islnk():
                    raise RuntimeError(f"unsafe member in archive: {m.name}")
            t.extractall(dest)


def main(argv: list[str]) -> None:
    keys = list(FILES) if "--all" in argv else ([a for a in argv if not a.startswith("-")] or ["bgl", "openstack"])
    for k in keys:
        fname, folder = FILES[k]
        dest = ROOT / "data" / "raw" / "full" / folder
        dest.mkdir(parents=True, exist_ok=True)
        archive = dest / fname
        if not archive.exists():
            print(f"downloading {fname} ...", flush=True)
            urllib.request.urlretrieve(BASE.format(fname), archive)
        print(f"extracting {fname} -> {dest.relative_to(ROOT)}")
        _safe_extract(archive, dest)
        print("  files:", ", ".join(p.name for p in sorted(dest.rglob("*")) if p.is_file() and p != archive)[:300])


if __name__ == "__main__":
    main(sys.argv[1:])
