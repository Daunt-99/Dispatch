import pytest
from test_api import client as client

from app.printing import qr_svg
from app.security import limiter


@pytest.fixture(autouse=True)
def isolated_rate_state(monkeypatch):
    limiter.clients.clear()
    qr_svg.cache_clear()
    monkeypatch.setenv("DISPATCH_RATE_LIMIT", "0")
    monkeypatch.setenv("DISPATCH_OPTIMIZE_LIMIT", "0")
    monkeypatch.delenv("DISPATCH_API_KEY", raising=False)
