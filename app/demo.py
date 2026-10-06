"""Recorded demo and presentation data, never a fallback for arbitrary plans."""

import json
import re
from html import escape
from pathlib import Path

STATIC = Path(__file__).parent / "static"
SAMPLE = Path(__file__).parent / "data" / "chicago-sample.json"
BENCHMARK = Path(__file__).resolve().parents[1] / "docs" / "benchmark.md"


def demo_data():
    # A fresh object prevents export generation or a request mutating the fixture.
    return json.loads(SAMPLE.read_text())


def benchmark_savings():
    try:
        text = BENCHMARK.read_text()
        row = re.search(
            r"^\| Chicago round trip \|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)%\s*\|",
            text,
            re.M,
        )
        if row and 0 <= float(row[3]) <= 100 and float(row[1]) > 0:
            return row[
                3
            ] + "%", f"{row[1]} → {row[2]} minutes driving in our recorded Chicago benchmark."
    except (OSError, ValueError):
        pass
    return "Unavailable", "The recorded benchmark is unavailable. No savings estimate is invented."


def page(name):
    savings, note = benchmark_savings()
    text = (STATIC / name).read_text()
    manifest = json.loads((STATIC / "built" / "manifest.json").read_text())
    for source, built in manifest.items():
        text = text.replace(f"/static/{source}", f"/static/built/{built}")
    return (
        text.replace("__SAVINGS__", escape(savings))
        .replace("__BENCHMARK_NOTE__", escape(note))
        .replace("__SAMPLE_DATA__", json.dumps(demo_data()).replace("<", "\\u003c"))
    )
