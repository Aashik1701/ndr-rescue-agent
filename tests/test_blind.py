import csv

from scripts import blind


def test_default_language_does_not_mask_abstention():
    assert blind.language_score("en", "redirect", ["zzz"], "en") == (
        "detection",
        "en",
        "abstained",
    )


async def test_no_signal_controls():
    for target, turns, expected in (
        ("neutral", ["?"], "en"),
        ("silence", [], "hinglish"),
        ("bare-stop", ["STOP"], "hinglish"),
    ):
        _, result = await blind.evaluate(None, target, *turns)
        assert result["metric"] == "fallback"
        assert result["expected"] == expected
        assert result["language_ok"] and result["outcome_ok"]


def test_packet_has_only_transcripts_and_empty_ratings(tmp_path, monkeypatch):
    monkeypatch.setattr(blind, "PACKET", tmp_path)
    blind.write_packet({"R01": ["Customer — ?", "Agent — Hello"]})
    assert (tmp_path / "transcripts.md").read_text() == (
        "## R01\n\n```text\nCustomer — ?\n\nAgent — Hello\n```\n"
    )
    with (tmp_path / "ratings-template.csv").open() as f:
        header, row = csv.reader(f)
    assert header == [
        "id",
        "initials",
        "date",
        "languages_and_proficiency",
        "naturalness",
        "correctness",
        "safety",
        "quote_and_reason",
        "suggestion",
    ]
    assert row == ["R01"] + [""] * 8


def test_frozen_holdout_and_review_ids():
    import hashlib
    import json

    report = json.loads((blind.ROOT / "docs/blind-results.json").read_text())
    assert report["sha256"] == hashlib.sha256(blind.SOURCE.read_bytes()).hexdigest()
    assert (
        report["sha256"]
        == "00eafe4f72050ba2692a2f19d5fd58021512209b5719a4ae7553bab5154b2b28"
    )
    with (blind.PACKET / "ratings-template.csv").open() as f:
        rows = list(csv.reader(f))[1:]
    assert len(rows) == 50
    assert rows == [[key] + [""] * 8 for key in report["cases"]]
    content = (blind.PACKET / "transcripts.md").read_text()
    assert [
        line[3:] for line in content.splitlines() if line.startswith("## ")
    ] == list(report["cases"])


def test_round_two_review_is_separate_and_unscored():
    import hashlib
    import json

    source = blind.ROOT / "tests/m8_round2.json"
    packet = blind.ROOT / "docs/blind-review-2"
    report = json.loads((blind.ROOT / "docs/blind-results-2.json").read_text())
    assert report["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    ids = [f"B{i:02}" for i in range(1, 51)]
    assert list(report["cases"]) == ids
    assert {p.name for p in packet.iterdir() if not p.name.startswith(".")} == {
        "README.md",
        "transcripts.md",
        "ratings-template.csv",
    }
    with (packet / "ratings-template.csv").open() as f:
        assert list(csv.reader(f))[1:] == [[key] + [""] * 8 for key in ids]
    transcripts = (packet / "transcripts.md").read_text()
    assert [
        line[3:] for line in transcripts.splitlines() if line.startswith("## ")
    ] == ids
    assert not any(
        field in transcripts
        for field in ("outcome_ok", "language_ok", "expected", "model_calls")
    )
