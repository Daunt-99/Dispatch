"""Run inside Dispatch's container: prove both regional providers and fleet routing work."""

import json
from urllib.request import Request, urlopen


def main() -> None:
    with urlopen("http://photon:2322/api/?q=Luxembourg&limit=3", timeout=30) as response:
        assert json.load(response)["features"], "Photon returned no regional places"
    plan = {
        "depot": {"id": "d", "name": "Luxembourg station", "lat": 49.5996, "lng": 6.1342},
        "stops": [
            {"id": "a", "name": "City center", "lat": 49.6102, "lng": 6.1314},
            {"id": "b", "name": "Kirchberg", "lat": 49.6228, "lng": 6.1455},
        ],
        "vehicles": [
            {"id": "v1", "name": "Van 1", "capacity": 1},
            {"id": "v2", "name": "Van 2", "capacity": 1},
        ],
    }
    request = Request(
        "http://127.0.0.1:8000/api/optimize",
        data=json.dumps(plan).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=60) as response:
        result = json.load(response)
    assert result["vehicle_count"] == 2
    assert sorted(r["stop_count"] for r in result["vehicle_routes"]) == [1, 1]
    assert result["drive_seconds"] > 0
    assert all(len(r["geometry"]["coordinates"]) > 2 for r in result["vehicle_routes"])
    print("Self-hosted Photon search + OSRM road geometry + capacity-constrained fleet: passed.")


if __name__ == "__main__":
    main()
