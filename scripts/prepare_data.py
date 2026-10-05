"""Initialize named volumes once; download/extract failures never mark them ready."""

import os
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen


def download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".part")
    try:
        with urlopen(url, timeout=120) as source, temporary.open("wb") as output:
            shutil.copyfileobj(source, output)
        if not temporary.stat().st_size:
            raise ValueError("The region download was empty.")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def extract_photon(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        with tarfile.open(archive, "r:bz2") as bundle:
            members = bundle.getmembers()
            if not members or not all(
                (m.isdir() or m.isfile())
                and not Path(m.name).is_absolute()
                and ".." not in Path(m.name).parts
                and bool(Path(m.name).parts)
                and Path(m.name).parts[0] == "photon_data"
                for m in members
            ):
                raise ValueError("Expected a regular-file archive rooted at photon_data.")
            bundle.extractall(temporary, members=members, filter="data")
        index = Path(temporary) / "photon_data"
        if not any(p.is_file() for p in index.rglob("*")):
            raise ValueError("The Photon index is empty.")
        index.replace(destination / "photon_data")


def main() -> None:
    roads = Path(os.getenv("OSRM_DATA_DIR", "/roads")) / "region.osm.pbf"
    photon = Path(os.getenv("PHOTON_DATA_DIR", "/geocoder"))
    if not roads.exists():
        download(os.environ["PBF_URL"], roads)
    if not (photon / "photon_data").exists():
        archive = photon / "index.tar.bz2"
        download(os.environ["PHOTON_DB_URL"], archive)
        try:
            extract_photon(archive, photon)
        finally:
            archive.unlink(missing_ok=True)
    # Embedded OpenSearch must run without root, including its persisted files.
    if os.geteuid() == 0:
        os.chown(photon, 10001, 10001)
        for path in photon.rglob("*"):
            os.chown(path, 10001, 10001)
    print("Region PBF and Photon index are ready.")


if __name__ == "__main__":
    main()
