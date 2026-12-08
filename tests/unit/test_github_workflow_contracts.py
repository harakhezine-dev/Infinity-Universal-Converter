"""Contract tests for GitHub Actions workflow interpolation and release guards."""

from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github" / "workflows"


def test_workflows_do_not_escape_github_actions_expression_openers():
    workflows = sorted(
        (*WORKFLOW_DIR.glob("*.yml"), *WORKFLOW_DIR.glob("*.yaml")),
        key=lambda path: path.name.casefold(),
    )
    assert workflows, "No GitHub Actions workflows were found"

    for workflow in workflows:
        source = workflow.read_text(encoding="utf-8")
        assert re.search(r"\\\$\{\{", source) is None, (
            f"{workflow.relative_to(ROOT)} contains a backslash-escaped "
            "GitHub Actions expression; the runner would treat it literally"
        )


def test_draft_release_is_manual_publication_only_and_fail_closed():
    workflow = WORKFLOW_DIR / "draft-release.yml"
    source = workflow.read_text(encoding="utf-8")

    assert "workflow_run:" in source
    assert "types: [completed]" in source
    assert "--draft" in source
    assert "IUC_LEGAL_REVIEW_APPROVED" in source
    assert "IUC_NATIVE_LICENSE_MAPPING_VERIFIED" in source
    assert "IUC_QT_RELINK_TEST_APPROVED" in source
    assert "IUC_NATIVE_DEPENDENCY_REVIEW_APPROVED" in source
    assert "redistribution_cleared" in source
    assert "git merge-base --is-ancestor" in source


def test_defender_scan_waits_for_completed_event_and_checks_detections():
    script = ROOT / "scripts" / "scan_windows_package.ps1"
    source = script.read_text(encoding="utf-8")

    assert "Id = 1000" in source
    assert "Id = 1001, 1002" in source
    assert "Id = 1006, 1116" in source
    assert "Wait-ForDefenderScanCompletion" in source
    assert 'Status "completed-no-new-detections"' in source


def test_qt_replacement_smoke_waits_for_exit_and_preserves_backup():
    script = ROOT / "scripts" / "test_qt_replacement_smoke.ps1"
    source = script.read_text(encoding="utf-8")

    assert "Wait-ForProcessExit" in source
    assert "$Process.WaitForExit($TimeoutSeconds * 1000)" in source
    assert "Restore-OriginalQtLibrary" in source
    assert "FileShare]::None" in source
    assert "original backup retained" in source
    assert "Qt replacement cleanup could not confirm process exit" in source


def test_signing_is_limited_to_tagged_release_environment():
    workflow = WORKFLOW_DIR / "windows-package.yml"
    source = workflow.read_text(encoding="utf-8")

    assert "production-release" in source
    assert "validation" in source
    assert source.count("if: startsWith(github.ref, 'refs/tags/v')") >= 2
    assert "IUC_SIGNING_CERT_PFX_BASE64" in source


def test_native_dependency_audit_resolves_only_present_windows_system_dlls():
    script = ROOT / "scripts" / "inspect_native_dependencies.ps1"
    source = script.read_text(encoding="utf-8")

    assert "$systemDirectory = [Environment]::SystemDirectory" in source
    assert '"icuuc.dll"' in source
    assert '"d3d12.dll"' in source
    assert "Test-Path -LiteralPath (Join-Path $systemDirectory $dependency)" in source


def test_runtime_license_inventory_pins_openssl_and_records_sqlite():
    script = ROOT / "scripts" / "prepare_windows_package.py"
    source = script.read_text(encoding="utf-8")

    assert 'EXPECTED_CPYTHON_OPENSSL_VERSION = "3.0.16"' in source
    assert 'EXPECTED_CRYPTOGRAPHY_OPENSSL_VERSION = "4.1.1"' in source
    assert "_extract_openssl_version" in source
    assert "_cryptography_openssl_version" in source
    assert '"linkage": "statically-linked"' in source
    assert "cryptography_shared_openssl_files" in source
    assert '"openssl_runtimes": openssl_runtimes' in source
    assert "ssl.OPENSSL_VERSION" in source
    assert "OpenSSL/LICENSE.txt" in source
    assert "sqlite3.sqlite_version" in source
    assert "SQLite/PUBLIC-DOMAIN-NOTICE.txt" in source
    assert '"qt_license_mode": "LGPL-3.0-only"' in source


def test_defender_custom_scan_does_not_require_realtime_protection():
    script = ROOT / "scripts" / "scan_windows_package.ps1"
    source = script.read_text(encoding="utf-8")

    assert "if (-not $status.AMServiceEnabled -or -not $status.AntivirusEnabled)" in source
    assert "-or -not $status.RealTimeProtectionEnabled" not in source
    assert "real_time_protection_enabled = $realTimeProtectionEnabled" in source
    assert "Start-MpScan -ScanType CustomScan" in source


def test_third_party_notice_matches_static_cryptography_openssl_runtime():
    notice = (ROOT / "docs" / "third-party-notices.md").read_text(encoding="utf-8")

    assert "OpenSSL 4.1.1 runtime is statically linked" in notice
    assert "does not ship a separate libcrypto/libssl DLL pair" in notice
    assert "cryptography OpenSSL 3.5.9 DLL pair" not in notice



def test_code_signing_is_optional_for_tagged_windows_builds():
    workflow = (WORKFLOW_DIR / "windows-package.yml").read_text(encoding="utf-8")
    manifest = (ROOT / "scripts" / "create_release_manifest.py").read_text(encoding="utf-8")
    draft_release = (WORKFLOW_DIR / "draft-release.yml").read_text(encoding="utf-8")

    assert workflow.count("vars.IUC_ENABLE_CODE_SIGNING == 'true'") == 2
    assert '"signing_required": False' in manifest
    assert '"signing_policy": "optional"' in manifest
    assert 'signing_status -notin @("unsigned", "signed-and-verified")' in draft_release
    assert 'if ($manifest.signing_status -eq "signed-and-verified")' in draft_release
    assert "This release is unsigned. Windows may show Unknown Publisher or SmartScreen reputation warnings." in draft_release
