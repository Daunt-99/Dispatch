"""Ordered exports; navigation providers recalculate their own road routes."""

import csv
import io
from urllib.parse import urlencode
from xml.etree import ElementTree as ET


def clock(start_time, offset):
    h, m = map(int, start_time.split(":"))
    minutes = h * 60 + m + round(offset / 60)
    day, minutes = divmod(minutes, 1440)
    return f"{minutes // 60:02}:{minutes % 60:02}" + (f" (+{day}d)" if day else "")


def route_exports(points, result, start_time, service_minutes, source_note=None):
    by_id = {p.id: p for p in points}
    ordered = [by_id[i] for i in result["order"]]
    coord = lambda p: f"{p.lat:.6f},{p.lng:.6f}"
    google = []
    # Three waypoints per section stays within Google's mobile-browser limit.
    for start in range(0, len(ordered) - 1, 4):
        section = ordered[start : start + 5]
        params = {
            "api": "1",
            "origin": coord(section[0]),
            "destination": coord(section[-1]),
            "travelmode": "driving",
        }
        if len(section) > 2:
            params["waypoints"] = "|".join(coord(p) for p in section[1:-1])
        count = sum(
            p.id in {leg["to_id"] for leg in result["legs"] if not leg["is_return"]}
            for p in section[1:]
        )
        google.append(
            {
                "label": f"{section[0].name} → {section[-1].name} ({count} {'stop' if count == 1 else 'stops'})",
                "cue": "Opens in Google Maps",
                "url": "https://www.google.com/maps/dir/?" + urlencode(params),
            }
        )
    apple, google_legs = [], []
    for i, (a, b) in enumerate(zip(ordered, ordered[1:]), 1):
        label = f"{i}. {a.name} → {b.name}"
        apple.append(
            {
                "label": label,
                "url": "https://maps.apple.com/?"
                + urlencode({"saddr": coord(a), "daddr": coord(b), "dirflg": "d"}),
            }
        )
        google_legs.append(
            {
                "label": label,
                "url": "https://www.google.com/maps/dir/?"
                + urlencode(
                    {
                        "api": "1",
                        "origin": coord(a),
                        "destination": coord(b),
                        "travelmode": "driving",
                    }
                ),
            }
        )
    has_notes = any(p.delivery_notes for p in ordered)
    output = io.StringIO(newline="")
    writer = csv.writer(output)

    def write_row(values):
        writer.writerow(values + ([source_note] if source_note else []))

    writer.writerow(
        [
            "Sequence",
            "Location",
            "Latitude",
            "Longitude",
            "Arrival",
            "Service start",
            "Wait minutes",
            "Drive minutes",
            "Distance km",
            "Service minutes",
            "Window opens",
            "Window closes",
        ]
        + (["Delivery notes"] if has_notes else [])
        + (["Source"] if source_note else [])
    )
    safe = lambda value: (
        "'" + value
        if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n"))
        else value
    )
    first = ordered[0]
    write_row(
        [
            0,
            safe(first.name),
            first.lat,
            first.lng,
            clock(start_time, 0),
            clock(start_time, 0),
            0,
            0,
            0,
            0,
            "",
            "",
        ]
        + ([safe(first.delivery_notes)] if has_notes else [])
    )
    for i, leg in enumerate(result["legs"], 1):
        p = by_id[leg["to_id"]]
        window = p.time_window
        write_row(
            [
                i,
                safe(p.name),
                p.lat,
                p.lng,
                clock(start_time, leg["arrival_seconds"]),
                clock(start_time, leg["service_start_seconds"]),
                round(leg["waiting_seconds"] / 60, 3),
                round(leg["duration_seconds"] / 60, 3),
                round(leg["distance_meters"] / 1000, 3),
                0
                if leg["is_return"]
                else (p.service_minutes if p.service_minutes is not None else service_minutes),
                window.opens if window else "",
                window.closes if window else "",
            ]
            + ([safe(p.delivery_notes)] if has_notes else [])
        )
    for rest in result.get("breaks", []):
        write_row(
            [
                "Break",
                "Driver break; rest location not specified",
                "",
                "",
                clock(start_time, rest["start_seconds"]),
                clock(start_time, rest["start_seconds"]),
                0,
                0,
                0,
                rest["duration_seconds"] / 60,
                "",
                "",
            ]
            + ([""] if has_notes else [])
        )
    ns = "http://www.topografix.com/GPX/1/1"
    ET.register_namespace("", ns)
    tag = lambda name: f"{{{ns}}}{name}"
    root = ET.Element(tag("gpx"), version="1.1", creator="Dispatch")
    if source_note:
        metadata = ET.SubElement(root, tag("metadata"))
        ET.SubElement(metadata, tag("desc")).text = source_note
    rte = ET.SubElement(root, tag("rte"))
    ET.SubElement(rte, tag("name")).text = "Dispatch delivery order"
    for p in ordered:
        pt = ET.SubElement(rte, tag("rtept"), lat=str(p.lat), lon=str(p.lng))
        ET.SubElement(pt, tag("name")).text = p.name
    trk = ET.SubElement(root, tag("trk"))
    ET.SubElement(trk, tag("name")).text = "OSRM road geometry"
    seg = ET.SubElement(trk, tag("trkseg"))
    for lng, lat, *_ in result["geometry"]["coordinates"]:
        ET.SubElement(seg, tag("trkpt"), lat=str(lat), lon=str(lng))
    return {
        "google_maps": google,
        "google_maps_legs": google_legs,
        "apple_maps": apple,
        "csv": "\ufeff" + output.getvalue(),
        "gpx": ET.tostring(root, encoding="unicode", xml_declaration=True),
    }
