import io
import tarfile
from pathlib import Path

import pytest

from scripts import compose_smoke, prepare_data


def archive_at(path, name="photon_data/index/file", content=b"index", kind=None):
    with tarfile.open(path, "w:bz2") as archive:
        member = tarfile.TarInfo(name)
        member.size = len(content)
        if kind:
            member.type = kind
            member.linkname = "/etc/passwd"
            member.size = 0
        archive.addfile(member, io.BytesIO(content) if not kind else None)


def test_region_index_atomic_extraction_and_rejects_traversal(tmp_path):
    archive = tmp_path / "good.tar.bz2"
    archive_at(archive)
    destination = tmp_path / "data"
    prepare_data.extract_photon(archive, destination)
    assert (destination / "photon_data/index/file").read_bytes() == b"index"
    for name, kind in [
        ("../outside", None),
        ("/absolute", None),
        ("other/file", None),
        ("photon_data/link", tarfile.SYMTYPE),
        ("photon_data/link", tarfile.LNKTYPE),
    ]:
        archive_at(archive, name, kind=kind)
        target = tmp_path / "bad"
        with pytest.raises(ValueError, match="archive"):
            prepare_data.extract_photon(archive, target)
        assert not (target / "photon_data").exists()


def test_empty_index_and_failed_download_leave_no_ready_files(tmp_path, monkeypatch):
    archive = tmp_path / "empty.tar.bz2"
    with tarfile.open(archive, "w:bz2") as bundle:
        member = tarfile.TarInfo("photon_data")
        member.type = tarfile.DIRTYPE
        bundle.addfile(member)
    with pytest.raises(ValueError, match="empty"):
        prepare_data.extract_photon(archive, tmp_path / "out")
    monkeypatch.setattr(prepare_data, "urlopen", lambda *a, **kw: io.BytesIO(b"pbf"))
    target = tmp_path / "region.pbf"
    prepare_data.download("https://test.invalid/data", target)
    assert target.read_bytes() == b"pbf"
    monkeypatch.setattr(prepare_data, "urlopen", lambda *a, **kw: io.BytesIO(b""))
    with pytest.raises(ValueError, match="empty"):
        prepare_data.download("https://test.invalid/data", target)
    assert target.read_bytes() == b"pbf"
    assert not target.with_suffix(".pbf.part").exists()


def test_prepare_is_idempotent_and_assigns_nonroot_owner(tmp_path, monkeypatch):
    roads, geocoder = tmp_path / "roads", tmp_path / "geocoder"
    monkeypatch.setenv("OSRM_DATA_DIR", str(roads))
    monkeypatch.setenv("PHOTON_DATA_DIR", str(geocoder))
    monkeypatch.setenv("PBF_URL", "pbf")
    monkeypatch.setenv("PHOTON_DB_URL", "index")
    downloads, owners = [], []

    def download(url, target):
        downloads.append(url)
        target.parent.mkdir(parents=True, exist_ok=True)
        if url == "index":
            archive_at(target)
        else:
            target.write_bytes(b"pbf")

    monkeypatch.setattr(prepare_data, "download", download)
    monkeypatch.setattr(prepare_data.os, "geteuid", lambda: 0)
    monkeypatch.setattr(prepare_data.os, "chown", lambda path, uid, gid: owners.append((uid, gid)))
    prepare_data.main()
    prepare_data.main()
    assert downloads == ["pbf", "index"]
    assert (10001, 10001) in owners and all(pair in [(10001, 10001), (-1, -1)] for pair in owners)
    assert not (geocoder / "index.tar.bz2").exists()


def test_compose_smoke_checks_real_provider_shapes(monkeypatch, capsys):
    import json

    seen = []

    def fetch(request, **kwargs):
        seen.append(request)
        result = (
            {"features": [{"properties": {"name": "Luxembourg"}}]}
            if isinstance(request, str)
            else {
                "vehicle_count": 2,
                "drive_seconds": 100,
                "vehicle_routes": [
                    {"stop_count": 1, "geometry": {"coordinates": [[0, 0]] * 3}},
                    {"stop_count": 1, "geometry": {"coordinates": [[0, 0]] * 3}},
                ],
            }
        )
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(compose_smoke, "urlopen", fetch)
    compose_smoke.main()
    assert "passed" in capsys.readouterr().out
    assert seen[0].startswith("http://photon:")
    assert json.loads(seen[1].data)["vehicles"][0]["capacity"] == 1


def test_compose_ci_and_license_contract():
    root = Path(__file__).parents[1]
    compose = (root / "compose.yaml").read_text()
    assert "luxembourg-latest.osm.pbf" in compose and "photon-db-luxemburg" in compose
    assert "http://osrm:5000" in compose and "http://photon:2322" in compose
    assert "127.0.0.1:8000:8000" in compose
    assert "USER photon" in (root / "deploy/photon/Dockerfile").read_text()
    assert "[push, pull_request]" in (root / ".github/workflows/test.yml").read_text()
    assert "--cov-report=html" in (root / ".github/workflows/test.yml").read_text()
    assert "Permission is hereby granted" in (root / "LICENSE").read_text()
