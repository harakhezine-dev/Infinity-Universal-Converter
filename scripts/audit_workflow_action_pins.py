"""Fail closed when a GitHub Actions workflow uses an unpinned action."""

from __future__ import annotations

import re
from pathlib import Path

ACTION_LINE = re.compile(
    r"^\s*uses:\s*(?P<reference>[^\s#]+)(?:\s+#\s*(?P<comment>.*))?$"
)
IMMUTABLE_SHA = re.compile(r"^[0-9a-fA-F]{40}$")
CONTAINER_DIGEST = re.compile(r"^docker://.+@sha256:[0-9a-fA-F]{64}$")


def audit_workflow_file(path: Path) -> list[str]:
    errors: list[str] = []
    for line_number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), start=1
    ):
        match = ACTION_LINE.match(line)
        if not match:
            continue
        reference = match.group("reference")
        if reference.startswith("./"):
            continue
        if reference.startswith("docker://"):
            if not CONTAINER_DIGEST.fullmatch(reference):
                errors.append(
                    f"{path}:{line_number}: Docker action must use an immutable sha256 digest"
                )
            continue
        if "@" not in reference:
            errors.append(
                f"{path}:{line_number}: action must be pinned to a full commit SHA: {reference}"
            )
            continue
        action_ref = reference.rsplit("@", 1)[1]
        if not IMMUTABLE_SHA.fullmatch(action_ref):
            errors.append(
                f"{path}:{line_number}: action reference is not a 40-character commit SHA: {reference}"
            )
    return errors


def audit_workflows(workflow_dir: Path) -> list[str]:
    workflow_dir = Path(workflow_dir)
    if workflow_dir.is_symlink() or not workflow_dir.is_dir():
        raise ValueError("Workflow directory must be a real directory")
    files = sorted(workflow_dir.glob("*.yml")) + sorted(
        workflow_dir.glob("*.yaml")
    )
    if not files:
        raise ValueError("No GitHub Actions workflow files were found")
    errors: list[str] = []
    for path in files:
        if path.is_symlink() or not path.is_file():
            errors.append(f"{path}: workflow file is not a regular file")
            continue
        errors.extend(audit_workflow_file(path))
    return errors


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    errors = audit_workflows(root / ".github" / "workflows")
    if errors:
        print("\n".join(errors))
        return 1
    print("All GitHub Actions references are immutable commit-SHA or digest pinned.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
