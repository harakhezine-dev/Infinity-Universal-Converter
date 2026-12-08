from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_gate7_remains_preparation_until_gates_zero_to_six_are_closed():
    runbook = (ROOT / "docs" / "gate-7-release-authorization.md").read_text(encoding="utf-8")
    readiness = (ROOT / "docs" / "release-readiness.md").read_text(encoding="utf-8")

    assert "Status: preparation only" in runbook
    assert "Gates 0–6 are closed" in runbook
    assert "Gate 7 cannot pass until Gates 0–6" in readiness
    assert "Gate 7 release authorization runbook" in readiness


def test_gate7_keeps_merge_tag_and_publication_as_separate_owner_actions():
    runbook = (ROOT / "docs" / "gate-7-release-authorization.md").read_text(encoding="utf-8")

    normalized = " ".join(runbook.split())
    assert "Merge authorization" in runbook
    assert "Tag authorization" in runbook
    assert "Public publication authorization" in runbook
    assert "must not merge PRs, create or move version tags, or publish a public release" in normalized


def test_gate7_allows_unsigned_release_only_with_disclosure_and_integrity_evidence():
    runbook = (ROOT / "docs" / "gate-7-release-authorization.md").read_text(encoding="utf-8")

    assert "signing_required: false" in runbook
    assert "Unknown Publisher or SmartScreen reputation warnings" in runbook
    assert "SHA-256 verification" in runbook
    assert "independent legal approval" in runbook
