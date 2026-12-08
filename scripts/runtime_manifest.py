"""Create and verify a SHA-256 inventory for the frozen Windows runtime."""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, subprocess, tomllib
from pathlib import Path, PurePosixPath
from typing import Any

MANIFEST_NAME = "iuc-runtime-manifest.json"
NATIVE_SUFFIXES = {".dll", ".exe", ".pyd", ".ocx", ".sys", ".so", ".dylib"}
MAX_MANIFEST_BYTES = 32 * 1024 * 1024
_REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _assert_safe_root(root: Path) -> Path:
    root = Path(root)
    try:
        info = root.lstat()
    except OSError as exc:
        raise RuntimeError(f"Runtime root is unavailable: {root}") from exc
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE_FLAG:
        raise RuntimeError("Runtime root must be a real directory, not a link or reparse point")
    return root.resolve(strict=True)


def _walk_regular_files(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for path in root.rglob("*"):
        try:
            info = path.lstat()
        except OSError as exc:
            raise RuntimeError(f"Runtime entry cannot be inspected: {path}") from exc
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE_FLAG:
            raise RuntimeError(f"Runtime contains a link or reparse point: {path}")
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError(f"Runtime contains a special file: {path}")
        relative = path.relative_to(root).as_posix()
        if not relative or relative in files:
            raise RuntimeError(f"Runtime contains a duplicate or empty path: {relative!r}")
        files[relative] = path
    return files


def _is_packaged_license_notice(relative: str) -> bool:
    """Recognize PyInstaller data paths in both legacy and v6+ onedir layouts."""
    parts = PurePosixPath(relative).parts
    return (
        len(parts) >= 2 and parts[0] == "_licenses"
    ) or (
        len(parts) >= 3 and parts[0] == "_internal" and parts[1] == "_licenses"
    )


def _hash_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            total += len(chunk)
            digest.update(chunk)
    return total, digest.hexdigest()


def _source_commit() -> str:
    """Resolve the full Git commit used for this runtime build."""
    candidates = (
        os.environ.get("IUC_SOURCE_COMMIT", ""),
        os.environ.get("GITHUB_SHA", ""),
    )
    for value in candidates:
        value = value.strip().lower()
        if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value):
            return value

    repository_root = Path(__file__).resolve().parents[1]
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repository_root,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            "Could not resolve the exact source commit for the runtime manifest"
        ) from exc

    value = result.stdout.strip().lower()
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value):
        raise RuntimeError("Git returned an invalid 40- or 64-character source object ID for the runtime manifest")
    return value


def _project_version() -> str:
    project_file = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with project_file.open("rb") as stream:
        version = str(tomllib.load(stream)["project"]["version"])
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise RuntimeError("Project version is not a valid release version")
    return version


def create_manifest(root: Path) -> Path:
    """Hash every regular file in the frozen application directory."""
    resolved_root = _assert_safe_root(root)
    target = resolved_root / MANIFEST_NAME
    if target.exists() or target.is_symlink():
        raise RuntimeError(f"Refusing to replace an existing runtime manifest: {target}")
    files = _walk_regular_files(resolved_root)
    if not files:
        raise RuntimeError("Frozen runtime contains no files")
    entries: list[dict[str, Any]] = []
    native_files: list[str] = []
    license_files: list[str] = []
    for relative, path in sorted(files.items()):
        size, digest = _hash_file(path)
        entries.append({"path": relative, "size_bytes": size, "sha256": digest})
        if path.suffix.casefold() in NATIVE_SUFFIXES:
            native_files.append(relative)
        if _is_packaged_license_notice(relative) and size:
            license_files.append(relative)
    if not native_files:
        raise RuntimeError("Frozen runtime contains no inventoried native binaries")
    if not license_files:
        raise RuntimeError("Frozen runtime contains no packaged third-party license notices")
    manifest = {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "version": _project_version(),
        "architecture": "windows-x64",
        "source_commit": _source_commit(),
        "manifest_excludes_itself": True,
        "installer_generated_exclusions": ["Uninstall.exe"],
        "file_count": len(entries),
        "native_file_count": len(native_files),
        "native_files": native_files,
        "license_notice_files": license_files,
        "files": entries,
    }
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(payload) > MAX_MANIFEST_BYTES:
        raise RuntimeError("Runtime manifest exceeds its safe size limit")
    with target.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    return target


def verify_manifest(root: Path) -> dict[str, Any]:
    """Verify the exact installed file set and every recorded SHA-256 digest."""
    resolved_root = _assert_safe_root(root)
    manifest_path = resolved_root / MANIFEST_NAME
    try:
        info = manifest_path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE_FLAG or not 0 < info.st_size <= MAX_MANIFEST_BYTES:
            raise RuntimeError("Runtime manifest is missing, unsafe or oversized")
        payload = manifest_path.read_bytes()
        if len(payload) != info.st_size:
            raise RuntimeError("Runtime manifest changed while being read")
        manifest = json.loads(payload.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Runtime manifest is missing or invalid") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1 or manifest.get("product") != "Infinity Universal Converter" or manifest.get("architecture") != "windows-x64" or manifest.get("manifest_excludes_itself") is not True or manifest.get("installer_generated_exclusions") != ["Uninstall.exe"]:
        raise RuntimeError("Runtime manifest metadata is unsupported")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("Runtime manifest has no file inventory")
    expected: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError("Runtime manifest contains an invalid file entry")
        relative, digest, size = entry.get("path"), entry.get("sha256"), entry.get("size_bytes")
        if not isinstance(relative, str) or "\\" in relative or ":" in relative or relative.startswith("/") or relative == MANIFEST_NAME or any(part in {"", ".", ".."} for part in PurePosixPath(relative).parts) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) or isinstance(size, bool) or not isinstance(size, int) or size < 0 or relative in expected:
            raise RuntimeError("Runtime manifest contains an unsafe or duplicate file entry")
        expected[relative] = entry
    actual = _walk_regular_files(resolved_root)
    actual.pop(MANIFEST_NAME, None)
    # NSIS creates this per-user uninstaller during installation; it is not
    # part of the pre-installer PyInstaller tree and has its own install test.
    actual.pop("Uninstall.exe", None)
    if set(actual) != set(expected):
        missing, unexpected = sorted(set(expected) - set(actual)), sorted(set(actual) - set(expected))
        raise RuntimeError(f"Installed runtime file set differs from manifest; missing={missing[:5]}, unexpected={unexpected[:5]}")
    native_files, license_files = [], []
    for relative, path in actual.items():
        size, digest = _hash_file(path)
        entry = expected[relative]
        if size != entry["size_bytes"] or digest != entry["sha256"]:
            raise RuntimeError(f"Installed runtime integrity check failed: {relative}")
        if path.suffix.casefold() in NATIVE_SUFFIXES:
            native_files.append(relative)
        if _is_packaged_license_notice(relative) and size:
            license_files.append(relative)
    if manifest.get("file_count") != len(entries) or manifest.get("native_file_count") != len(native_files) or set(manifest.get("native_files", [])) != set(native_files) or set(manifest.get("license_notice_files", [])) != set(license_files) or not native_files or not license_files:
        raise RuntimeError("Runtime native-binary or license inventory is inconsistent")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--create", action="store_true")
    group.add_argument("--verify", action="store_true")
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    if args.create:
        path = create_manifest(args.root)
        print(f"Created runtime manifest: {path}")
    else:
        manifest = verify_manifest(args.root)
        print(f"Verified frozen runtime: {manifest['file_count']} files, {manifest['native_file_count']} native binaries, {len(manifest['license_notice_files'])} license notices")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
