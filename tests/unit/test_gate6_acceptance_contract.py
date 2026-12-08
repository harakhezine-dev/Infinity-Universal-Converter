from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_gate6_runbook_keeps_real_client_acceptance_as_a_hard_gate():
    runbook = (ROOT / "docs" / "gate-6-clean-machine-acceptance.md").read_text(encoding="utf-8")
    assert "preparation only" in runbook
    assert "Windows 11" in runbook and "Windows 10" in runbook
    assert "networking disconnected" in runbook
    assert "no separately installed converter engines" in runbook
    assert "A preflight pass" in runbook


def test_gate6_preflight_is_fail_closed_and_does_not_mutate_network_state():
    script = (ROOT / "scripts" / "prepare_gate6_evidence.ps1").read_text(encoding="utf-8")
    for token in (
        "ExpectedInstallerSha256",
        "ExpectedSignerThumbprint",
        "Get-AuthenticodeSignature",
        "Get-NetAdapter -Physical",
        "Get-NetRoute",
        "tesseract",
        "soffice",
        "preflight_passed",
        "detection_scope",
        "exit 2",
    ):
        assert token in script
    assert "New-NetFirewallRule" not in script
    assert "Disable-NetAdapter" not in script
    assert "Enable-NetAdapter" not in script


def test_gate6_is_linked_from_the_release_gate_source_of_truth():
    readiness = (ROOT / "docs" / "release-readiness.md").read_text(encoding="utf-8")
    assert "gate-6-clean-machine-acceptance.md" in readiness
    assert "no physical Windows 10/11 client acceptance has been claimed" in readiness
