import io
import json
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

from scripts import compose_smoke, prepare_data


@pytest.mark.parametrize("port, expected", [(None, "8000"), ("10000", "10000"), ("", "8000")])
def test_container_uses_platform_port_and_preserves_local_default(tmp_path, port, expected):
    root = Path(__file__).parents[1]
    command = next(
        line[4:]
        for line in (root / "Dockerfile").read_text().splitlines()
        if line.startswith("CMD ")
    )
    launcher = tmp_path / "uvicorn"
    launcher.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    launcher.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{tmp_path}:{env['PATH']}"
    env.pop("PORT", None)
    if port is not None:
        env["PORT"] = port
    result = subprocess.run(
        json.loads(command), env=env, capture_output=True, text=True, check=True
    )
    assert result.stdout.splitlines() == ["app.main:app", "--host", "0.0.0.0", "--port", expected]


def test_render_is_free_single_service_with_health_and_real_providers():
    root = Path(__file__).parents[1]
    config = (root / "render.yaml").read_text()
    assert config.count("type: web") == 1
    assert "plan: free" in config and "runtime: docker" in config
    assert "healthCheckPath: /api/health" in config
    assert "autoDeployTrigger: checksPass" in config
    assert "https://router.project-osrm.org" in config
    assert "https://photon.komoot.io" in config
    assert "databases:" not in config and "disk:" not in config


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
    regional_ci = (root / ".github/workflows/compose.yml").read_text()
    assert (
        "PBF_URL: https://download.openstreetmap.fr/extracts/europe/luxembourg-latest.osm.pbf"
        in regional_ci
    )
    assert "docker compose exec -T dispatch python /tmp/compose_smoke.py" in regional_ci
    assert "Permission is hereby granted" in (root / "LICENSE").read_text()


def test_region_download_retries_timeouts_atomically(tmp_path, monkeypatch):
    calls, delays = [], []
    target = tmp_path / "region.pbf"
    target.write_bytes(b"existing")

    def download(*args, **kwargs):
        calls.append(kwargs["timeout"])
        if len(calls) < 3:
            raise TimeoutError("temporary timeout")
        return io.BytesIO(b"new region")

    monkeypatch.setattr(prepare_data, "urlopen", download)
    monkeypatch.setattr(prepare_data, "sleep", delays.append)
    prepare_data.download("https://test.invalid/region", target)
    assert calls == [120] * 3 and delays == [2, 4] and target.read_bytes() == b"new region"
    assert not target.with_suffix(".pbf.part").exists()


def test_region_download_exhausted_retries_preserve_prior_file(tmp_path, monkeypatch):
    from urllib.error import URLError

    target = tmp_path / "region.pbf"
    target.write_bytes(b"existing")
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise URLError("offline")

    monkeypatch.setattr(prepare_data, "urlopen", fail)
    monkeypatch.setattr(prepare_data, "sleep", lambda seconds: None)
    with pytest.raises(URLError):
        prepare_data.download("https://test.invalid/region", target)
    assert len(calls) == 3 and target.read_bytes() == b"existing"
    assert not target.with_suffix(".pbf.part").exists()
