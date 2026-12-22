from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.main import app


@pytest.mark.parametrize("available", [True, False])
async def test_readiness_uses_database(available):
    engine = MagicMock()
    conn = AsyncMock()
    engine.connect.return_value.__aenter__.return_value = conn
    if not available:
        conn.execute.side_effect = OSError("sensitive connection detail")
    app.state.engine = engine
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        response = await http.get("/api/health")
        assert response.status_code == (200 if available else 503)
        assert "sensitive" not in response.text
        conn.execute.assert_awaited_once()


async def test_eval_route_absent_by_default():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        assert (await http.post("/api/eval/conversations", json={})).status_code == 404
