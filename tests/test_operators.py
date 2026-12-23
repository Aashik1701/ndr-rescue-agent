import hashlib

import pytest

from app.config import operators


def entry(name="asha", role="agent", token="t"):
    return f"{name}:{role}:{hashlib.sha256(token.encode()).hexdigest()}"


@pytest.mark.parametrize(
    "raw",
    [
        "asha:agent:plain-token",
        entry(name="Asha Rao"),
        entry(name="shared"),
        entry(role="admin"),
        entry() + "," + entry(name="ben"),
        entry() + "," + entry(role="lead", token="other"),
        "asha",
    ],
)
def test_bad_entries_stop_startup_without_echoing_them(raw):
    with pytest.raises(ValueError) as failure:
        operators.parse(raw)
    assert "plain-token" not in str(failure.value)


def test_rotation_revocation_and_shared_token(monkeypatch):
    monkeypatch.setenv("OPS_TOKEN", "shared")
    monkeypatch.setenv("OPS_OPERATORS", "")
    assert operators.identify("Bearer shared") == operators.SHARED
    both = entry(token="old") + ", " + entry(token="new")
    monkeypatch.setenv("OPS_OPERATORS", both)
    assert operators.identify("Bearer old") == operators.identify("Bearer new")
    assert operators.identify("Bearer shared") is None
    monkeypatch.setenv("OPS_OPERATORS", entry(token="new"))
    assert operators.identify("Bearer old") is None
    for name in ("OPS_TOKEN", "OPS_OPERATORS"):
        monkeypatch.delenv(name)
    assert operators.identify("Bearer ") is None and operators.identify("") is None


def test_generated_entry_works(monkeypatch, capsys):
    assert operators.main(["lee", "lead"]) == 0
    lines = capsys.readouterr().out.split("\n")
    monkeypatch.setenv("OPS_OPERATORS", lines[4])
    assert operators.identify("Bearer " + lines[1]) == operators.Operator("lee", "lead")
    assert lines[1] not in lines[4]
    assert operators.main(["lee"]) == 2
