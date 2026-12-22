import json
from unittest.mock import AsyncMock

import httpx
import pytest

from scripts.probe_tms import Probe, compact, operation_id, shape


def test_redaction_preserves_contract_without_customer_data():
    row = {
        "customer": {
            "name": "Test Person",
            "phone": "9000000000",
            "preferred_language": "ta",
        },
        "address": {"line1": "Unit 4, Test St", "pincode": "600001"},
        "api_key": "private-key",
        "timeline": [{"event": "ADDRESS_UPDATED", "detail": "Unit 4, Test St"}],
    }
    result = shape({"data": [row, row], "next_page": 2})
    assert len(result["data"]) == 1
    assert result["next_page"] == 2
    assert result["data"][0]["customer"]["preferred_language"] == "ta"
    assert result["data"][0]["timeline"][0]["event"] == "ADDRESS_UPDATED"
    for value in ["9000000000", "Test Person", "Unit 4", "600001", "private-key"]:
        assert value not in compact(result)


def test_operation_id_is_canonical_and_scoped():
    args = ["tenant", "awb", "ndr", "reattempt"]
    payload = {"date": "2026-12-23", "slot": "morning"}
    key = operation_id(*args, payload)
    assert key == operation_id(*args, dict(reversed(payload.items())))
    assert len(key) == 64
    for index in range(len(args)):
        changed = args.copy()
        changed[index] += "-other"
        assert key != operation_id(*changed, payload)
    assert key != operation_id(*args, {**payload, "slot": "evening"})


@pytest.mark.parametrize("failure", [500, 429])
async def test_probe_retries_keep_identity_and_hide_secrets(
    monkeypatch, capsys, failure
):
    requests = []

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                failure,
                headers={"Retry-After": "4"},
                json={"error": {"message": "private"}},
            )
        return httpx.Response(200, json={"status": "REATTEMPT_SCHEDULED"})

    sleep = AsyncMock()
    monkeypatch.setattr("scripts.probe_tms.asyncio.sleep", sleep)
    async with httpx.AsyncClient(
        base_url="https://example.invalid", transport=httpx.MockTransport(respond)
    ) as http:
        probe = Probe(http)
        probe.key = "secret"
        body = {"slot": "morning", "note": "private"}
        status, _ = await probe.call(
            "shipments/AWB/reattempt", "shipments/test/reattempt", body, "stable"
        )
    assert status == 200
    assert len(requests) == 2
    for request in requests:
        assert request.headers["Idempotency-Key"] == "stable"
        assert request.headers["Authorization"] == "Bearer secret"
        assert json.loads(request.content) == body
    if failure == 429:
        sleep.assert_awaited_once_with(4)
    output = capsys.readouterr().out + "".join(probe.lines)
    assert "private" not in output and "secret" not in output


async def test_probe_records_permanent_error_once():
    def reject(request):
        return httpx.Response(422, json={"error": {"code": "BAD_DATE"}})

    async with httpx.AsyncClient(
        base_url="https://example.invalid", transport=httpx.MockTransport(reject)
    ) as http:
        probe = Probe(http)
        status, _ = await probe.call("invalid date", "test", {"date": "bad"}, "example")
    assert status == 422
    assert len(probe.calls) == 1
    assert "BAD_DATE" in "".join(probe.lines)
