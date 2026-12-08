"""Tests for immutable GitHub Actions reference auditing."""

from __future__ import annotations

from scripts.audit_workflow_action_pins import audit_workflow_file, audit_workflows


def test_accepts_full_commit_sha_and_local_action(tmp_path):
    workflow = tmp_path / "ci.yml"
    workflow.write_text(
        "steps:\n"
        "  - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567 # v6\n"
        "  - uses: ./.github/actions/local\n",
        encoding="utf-8",
    )

    assert audit_workflow_file(workflow) == []


def test_rejects_tags_branches_and_short_sha(tmp_path):
    workflow = tmp_path / "ci.yml"
    workflow.write_text(
        "steps:\n"
        "  - uses: actions/checkout@v6\n"
        "  - uses: owner/action@main\n"
        "  - uses: owner/action@0123456789abcdef\n",
        encoding="utf-8",
    )

    errors = audit_workflow_file(workflow)

    assert len(errors) == 3
    assert all("commit SHA" in error for error in errors)


def test_requires_digest_for_docker_actions(tmp_path):
    workflow = tmp_path / "container.yml"
    workflow.write_text(
        "steps:\n"
        "  - uses: docker://alpine:latest\n"
        "  - uses: docker://alpine@sha256:"
        + "a" * 64
        + "\n",
        encoding="utf-8",
    )

    errors = audit_workflow_file(workflow)

    assert len(errors) == 1
    assert "immutable sha256 digest" in errors[0]


def test_repository_workflows_are_sha_pinned():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]

    assert audit_workflows(root / ".github" / "workflows") == []
