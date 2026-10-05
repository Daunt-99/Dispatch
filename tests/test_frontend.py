"""Exercise the actual browser cost/reorder helpers without a JS dependency."""
from pathlib import Path
import shutil
import subprocess
import pytest


def test_frontend_reorder_and_instant_cost_comparison():
    node=shutil.which('node')
    if not node:
        pytest.skip('Node is needed for the dependency-free frontend checks (available in CI).')
    subprocess.run([node,'--test',str(Path(__file__).with_name('route-utils.test.cjs'))],check=True)
