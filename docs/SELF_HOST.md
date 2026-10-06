# Self-host OSRM and Photon

The chosen region is **Luxembourg**: GeoFabrik's country PBF plus GraphHopper's matching Photon 1.x index (the download directory spells it `luxemburg`). OSRM uses the published `v26.10.0-debian` image; Photon to 1.3.0, with Java 21 and non-root embedded OpenSearch. Provider `latest` datasets are snapshots from first preparation, not version-pinned or automatically refreshed.

Install Docker with Compose. Allow several GB of memory/disk; 4 GB Docker memory is a reasonable starting point for this small region, not a measured upper bound. Larger regions need much more. Initial startup downloads the road PBF, Photon index/JAR, and images, then preprocesses roads with MLD.

```sh
cp .env.example .env
docker compose config --quiet
docker compose --profile prepare run --rm prepare
docker compose --profile prepare run --rm osrm-prepare
docker compose up --build --wait --wait-timeout 300
```

Preparation skips existing data, uses temporary downloads and atomic Photon extraction, and marks OSRM ready only after successful extract/partition/customize. Run steps in order. Initialization runs as root to assign volume ownership; Photon runs as UID 10001, OSRM mounts roads read-only. Only Dispatch is exposed, on 127.0.0.1:8000; providers stay internal.

Use Luxembourg locations, such as a station depot at 49.5996, 6.1342 and the deliveries in [file formats](DETAILS.md#files). The Chicago sample lies outside this regional data and returns explicit errors. Search covers the region only. Include every road needed by your delivery area; boundary routes can be disconnected.

After startup, check the actual regional providers:

```sh
docker compose cp scripts/compose_smoke.py dispatch:/tmp/compose_smoke.py
docker compose exec -T dispatch python /tmp/compose_smoke.py
```

The smoke test checks Photon matches, OSRM geometry, and two capacity-constrained vehicles. Run it with `DISPATCH_API_KEY` unset; the UI supports a key normally. CI runs the same stack test on deployment/app changes, separately from mocked pytest tests.

## Another region or data update

Change **both** `PBF_URL` and `PHOTON_DB_URL` in `.env` to matching official GeoFabrik and compatible Photon 1.x regional extracts. This setup requires a matching prebuilt Photon index; building one from Nominatim is outside the quick-start. Use a new project name for independent volumes:

```sh
docker compose -p dispatch-new-region --profile prepare run --rm prepare
docker compose -p dispatch-new-region --profile prepare run --rm osrm-prepare
docker compose -p dispatch-new-region up --build --wait --wait-timeout 300
```

Stop the old stack first to free port 8000. New volumes preserve old data for rollback. Changing `.env` alone does not replace data. For updates, prepare/test new volumes and switch over; never overwrite a live Photon index. `docker compose down` retains volumes; adding `-v` permanently deletes that project's data.

## Troubleshooting and scope

Check `docker compose logs --tail=100 osrm photon dispatch`. Missing OSRM files mean incomplete preparation. Photon can need time to open its index; increase `--wait-timeout` for slow hosts. Startup waits for Photon health; app health confirms the process, not all upstream routes. Run the smoke test after startup. Download failures stop preparation without fallbacks. If Photon is killed, increase Docker memory and/or `PHOTON_JAVA_OPTIONS`; default heap is 1 GB and OpenSearch also uses native memory.

Docker is absent on the development Mac; the regional workflow supplies container build/start validation. Self-hosted routing/search still use OSM tiles and Google/Apple navigation over the internet. Data can be stale and never includes live traffic. Public deployment requires TLS, trusted proxies, and an appropriate gateway.

Sources: [official OSRM workflow](https://github.com/Project-OSRM/osrm-backend), [Photon usage](https://github.com/komoot/photon/blob/master/docs/usage.md), [GeoFabrik Luxembourg](https://download.geofabrik.de/europe/luxembourg.html), [Photon regional directory](https://download1.graphhopper.com/public/europe/luxemburg/).

Dataset initialization retries network failures up to three times (120-second read timeout per attempt, with 2/4-second backoff). Downloads stay atomic: partial files never replace a previous dataset or mark an index ready. A persistent provider outage still fails explicitly; retry preparation once the dataset host recovers.

Regional CI selects the [OpenStreetMap France Luxembourg extract](https://download.openstreetmap.fr/extracts/europe/) via `PBF_URL`, after Geofabrik's endpoint timed out on both the runner and a local availability check. The mirror returned HTTP 200 and provides real Luxembourg OSM PBF data; the existing Photon Luxembourg index also returned HTTP 200. This is a different real-data snapshot, not synthetic or approximate routing. Compose's default Geofabrik URL stays unchanged; to select the same mirror locally, set `PBF_URL=https://download.openstreetmap.fr/extracts/europe/luxembourg-latest.osm.pbf` in `.env` before preparation. Photon remains the Luxembourg index. Delete/rebuild initialized volumes only when you intend to refresh the datasets, following the region update instructions above. No live app API uses this mirror or silently changes its configured provider.
