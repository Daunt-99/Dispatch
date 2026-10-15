"""Escaped, self-contained driver sheets with locally generated navigation QR codes."""

import io
from functools import lru_cache
from html import escape
from typing import Any

import segno

from .exports import clock


@lru_cache(maxsize=128)
def qr_svg(url: str) -> str:
    output = io.BytesIO()
    segno.make(url, micro=False, error="m").save(
        output, kind="svg", scale=4, border=4, xmldecl=False, omitsize=True
    )
    return output.getvalue().decode("utf-8")


def driver_sheet(
    points, routes: list[dict[str, Any]], start_time: str, service_minutes: int, optimal: bool
) -> str:
    by_id = {p.id: p for p in points}
    pages = []
    for route in routes:
        if not route["legs"]:
            pages.append(
                f"<section><h1>{escape(route['vehicle_name'])}</h1><p>No deliveries assigned.</p></section>"
            )
            continue
        rows = []
        for i, leg in enumerate(route["legs"], 1):
            p = by_id[leg["to_id"]]
            window = f"{p.time_window.opens}–{p.time_window.closes}" if p.time_window else "—"
            rows.append(
                f"<tr><td>{i}</td><td>{escape(p.name)}<br>{escape(p.delivery_notes)}<br><small>{escape(p.address or f'{p.lat:.6f}, {p.lng:.6f}')}</small></td><td>{clock(start_time, leg['arrival_seconds'])}</td><td>{clock(start_time, leg['service_start_seconds'])}</td><td>{leg['waiting_seconds'] / 60:.1f}</td><td>{0 if leg['is_return'] else p.demand}</td><td>{escape(window)}</td></tr>"
            )
        qrs = "".join(
            f'<div class="qr"><h3>{escape(link["label"])}</h3>{qr_svg(link["url"])}<p><a href="{escape(link["url"], quote=True)}">Opens in Google Maps</a></p></div>'
            for link in route["exports"]["google_maps"]
        )
        rest_note = " ".join(
            f"Driver break {clock(start_time, rest['start_seconds'])}–{clock(start_time, rest['end_seconds'])}; rest location not specified."
            for rest in route.get("breaks", [])
        )
        proof = (
            {
                "total_driving": "Minimum driving verified.",
                "earliest_finish": "Earliest fleet finish verified.",
                "balanced_workload": "Workload objective minimum verified.",
            }.get(route.get("objective", "total_driving"))
            if optimal
            else "Feasible route; optimality unproven."
        )
        capacity = "Unlimited" if route["capacity"] is None else str(route["capacity"])
        pages.append(
            f'<section style="border-top:8px solid {route["color"]}"><h1>{escape(route["vehicle_name"])}</h1><p>{route["stop_count"]} deliveries · load {route["load"]} / capacity {capacity} · {route["drive_seconds"] / 60:.1f} min driving · finish {clock(start_time, route["total_seconds"])}</p><p>Depart {clock(start_time, 0)} from {escape(by_id[route["order"][0]].name)}. Default service: {service_minutes} min; per-stop overrides apply.</p><p>{escape(rest_note)}</p><table><thead><tr><th>#</th><th>Location</th><th>Arrive</th><th>Service starts</th><th>Wait min</th><th>Demand</th><th>Window</th></tr></thead><tbody>{"".join(rows)}</tbody></table><h2>Scan route sections in order</h2><div class="qrs">{qrs}</div><p class="note">Road estimates without live traffic. {proof} Google Maps recalculates roads and timing and does not enforce delivery windows. Scan every section in order; some Maps products ignore waypoints.</p></section>'
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Dispatch driver sheets</title><style>body{font:14px system-ui;margin:24px;color:#17242d}section{padding:20px 0;break-after:page}section:last-child{break-after:auto}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:8px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}small,.note{color:#586472}.qrs{display:flex;flex-wrap:wrap;gap:20px}.qr{width:210px;break-inside:avoid}.qr svg{width:190px;height:190px}.qr h3{font-size:12px}a{color:#176ba1}@page{size:A4 landscape;margin:12mm}@media print{body{margin:0}section{border-color:#333!important}thead{display:table-header-group}tr{break-inside:avoid}}</style></head><body>'
        + "".join(pages)
        + "</body></html>"
    )
