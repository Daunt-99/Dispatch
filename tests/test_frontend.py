"""Exercise the actual browser cost/reorder helpers without a JS dependency."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_frontend_reorder_and_instant_cost_comparison():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed for the dependency-free frontend checks (available in CI).")
    subprocess.run(
        [node, "--test", str(Path(__file__).with_name("route-utils.test.cjs"))], check=True
    )


def test_demo_fallback_boundaries():
    subprocess.run(
        [
            shutil.which("node") or "node",
            "--test",
            str(Path(__file__).with_name("demo-utils.test.cjs")),
        ],
        check=True,
    )
