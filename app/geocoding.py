"""Bounded, cached place autocomplete using Photon's OpenStreetMap index."""

import asyncio
import math
import os
import time
from collections import OrderedDict
from typing import Any

from fastapi import HTTPException

PHOTON_URL = os.getenv("PHOTON_URL", "https://photon.komoot.io").rstrip("/")
search_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
search_gate = asyncio.Semaphore(2)


async def search_places(client, query):
    query = " ".join(query.split())
    if len(query) < 3:
        raise HTTPException(422, "Enter at least three characters to search.")
    key = query.casefold()
    cached = search_cache.get(key)
    if cached and time.monotonic() - cached[0] < 3600:
        search_cache.move_to_end(key)
        return cached[1]

    async def fetch(businesses):
        params = [("q", query), ("limit", "8"), ("lang", "en"), ("dedupe", "0")]
        # A broad brand query can otherwise rank similarly named roads above stores.
        if businesses:
            params += [("osm_tag", "shop"), ("osm_tag", "amenity")]
        response = await client.get(f"{PHOTON_URL}/api/", params=params, timeout=12)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("features"), list):
            raise ValueError("Invalid geocoding response")
        return data["features"]

    async with search_gate:
        responses = await asyncio.gather(fetch(True), fetch(False), return_exceptions=True)
    for response in responses:
        if isinstance(response, asyncio.CancelledError):
            raise response
    if all(isinstance(r, BaseException) for r in responses):
        raise HTTPException(
            502,
            "Photon place search is throttled or temporarily unavailable. Wait and try again, or enter coordinates below.",
        )
    results, seen = [], set()
    for features in responses:
        if isinstance(features, BaseException):
            continue
        for feature in features:
            try:
                props = feature["properties"]
                if not isinstance(props, dict) or feature["geometry"].get("type") != "Point":
                    continue
                lng, lat = feature["geometry"]["coordinates"]
                if (
                    not math.isfinite(lat)
                    or not math.isfinite(lng)
                    or not -90 <= lat <= 90
                    or not -180 <= lng <= 180
                ):
                    continue
                street = " ".join(
                    str(props.get(k) or "") for k in ("housenumber", "street")
                ).strip()
                name = str(props.get("name") or street or props.get("city") or query)[:120]
                parts = [
                    street,
                    props.get("city")
                    or props.get("town")
                    or props.get("district")
                    or props.get("county"),
                    props.get("state"),
                    props.get("postcode"),
                    props.get("country"),
                ]
                address = ", ".join(dict.fromkeys(str(p) for p in parts if p))[:300]
                identity = (
                    (props.get("osm_type"), props.get("osm_id"))
                    if props.get("osm_id") is not None
                    else (lat, lng, name)
                )
                if identity in seen:
                    continue
                seen.add(identity)
                results.append(
                    {
                        "id": ":".join(map(str, identity)),
                        "name": name,
                        "address": address,
                        "lat": lat,
                        "lng": lng,
                        "kind": "Place"
                        if props.get("osm_key") in ("shop", "amenity")
                        else "Address or area",
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue
    results.sort(
        key=lambda p: 0 if p["name"].casefold() == key else 1 if p["kind"] == "Place" else 2
    )
    result = {"places": results[:8], "attribution": "Photon · © OpenStreetMap contributors"}
    search_cache[key] = (time.monotonic(), result)
    while len(search_cache) > 128:
        search_cache.popitem(last=False)
    return result
