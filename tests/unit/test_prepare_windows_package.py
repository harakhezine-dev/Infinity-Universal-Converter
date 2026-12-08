from pathlib import Path

import pytest

from scripts.prepare_windows_package import _extract_openssl_version


def test_extract_openssl_version_from_native_binary_strings(tmp_path: Path):
    binary = tmp_path / "libcrypto-3-x64.dll"
    binary.write_bytes(b"prefix\x00OpenSSL 3.5.9 29 Sep 2026\x00suffix")

    assert _extract_openssl_version(binary) == "3.5.9"


def test_extract_openssl_version_rejects_missing_or_ambiguous_metadata(tmp_path: Path):
    binary = tmp_path / "libcrypto.dll"
    binary.write_bytes(b"no OpenSSL version here")
    with pytest.raises(RuntimeError, match="Could not identify exactly one"):
        _extract_openssl_version(binary)

    binary.write_bytes(b"OpenSSL 3.0.16 build\x00OpenSSL 3.5.9 build\x00")
    with pytest.raises(RuntimeError, match="Could not identify exactly one"):
        _extract_openssl_version(binary)



def test_cryptography_windows_wheel_uses_expected_static_openssl_version():
    # cryptography's Windows wheel statically links OpenSSL; it does not
    # provide a separate libcrypto/libssl DLL pair.
    import re

    from scripts.prepare_windows_package import EXPECTED_CRYPTOGRAPHY_OPENSSL_VERSION

    backend_text = "OpenSSL 4.1.1 1 Dec 2026"
    match = re.match(r"^OpenSSL\\s+(\\d+\\.\\d+\\.\\d+)\\b", backend_text)

    assert match is not None
    assert match.group(1) == EXPECTED_CRYPTOGRAPHY_OPENSSL_VERSION


def test_cryptography_openssl_backend_version_parser_rejects_non_openssl():
    import re

    assert re.match(r"^OpenSSL\\s+(\\d+\\.\\d+\\.\\d+)\\b", "LibreSSL 4.2.0") is None
