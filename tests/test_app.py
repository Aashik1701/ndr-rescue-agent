from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.main import app, dist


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


BROWSER = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
CASE = "00000000-0000-4000-8000-000000000000"


@pytest.mark.skipif(not (dist / "assets").is_dir(), reason="build web first")
async def test_wrong_addresses_get_a_page_and_programs_get_json():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        for path, status in (
            ("/", 200),
            ("/ops", 200),
            ("/chat/" + CASE, 200),
            ("/inbox/" + CASE, 200),
            ("/chat/not-a-link", 404),
            ("/inbox/not-a-link", 404),
            ("/chat/", 404),
            ("/help", 404),
            ("/openapi.json", 404),
        ):
            page = await http.get(path, headers=BROWSER)
            assert (page.status_code, 'id="root"' in page.text) == (status, True), path
            assert page.headers["X-Frame-Options"] == "DENY"
            assert page.headers["Cache-Control"] == "no-store"
        for path in ("/api/nothing", "/assets/nothing.js"):
            answer = await http.get(path, headers=BROWSER)
            assert answer.status_code == 404 and 'id="root"' not in answer.text
        assert (await http.get("/help")).json() == {"detail": "Not Found"}
        assert (await http.post("/help", headers=BROWSER)).json() == {
            "detail": "Not Found"
        }
