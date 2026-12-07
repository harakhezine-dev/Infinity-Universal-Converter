"""Regression tests for the offline TXT/CSV/Markdown conversion engine."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import ConversionRequest
from app.engines.text import TextConversionEngine
from app.engines.builtin import create_default_engine_registry


def _convert(tmp_path: Path, source_name: str, source: bytes, target_name: str, **options):
    source_path = tmp_path / source_name
    output_path = tmp_path / target_name
    source_path.write_bytes(source)
    result = TextConversionEngine().convert(
        ConversionRequest(
            input_path=source_path,
            output_path=output_path,
            options=options,
        )
    )
    return result, output_path


def test_registry_contains_the_builtin_text_engine():
    registry = create_default_engine_registry()
    engine = registry.find("txt", "md")

    assert engine.engine_id == "python-text"
    assert registry.find("csv", "txt") is engine


def test_txt_to_markdown_uses_a_safe_fence_and_preserves_content(tmp_path):
    source = "မြန်မာစာ and English\nline two\n\n"
    result, output = _convert(
        tmp_path,
        "notes.txt",
        source.encode("utf-8"),
        "notes.md",
    )

    rendered = output.read_text(encoding="utf-8")
    fence = chr(96) * 3
    assert rendered.startswith(fence + "text\n")
    assert rendered.endswith(fence + "\n")
    assert source in rendered
    assert result.engine_id == "python-text"
    assert result.bytes_written == output.stat().st_size


def test_txt_to_markdown_chooses_a_longer_fence_if_required(tmp_path):
    source = "contains " + chr(96) * 3 + " inside text\n"
    _, output = _convert(
        tmp_path,
        "notes.txt",
        source.encode(),
        "notes.md",
    )
    rendered = output.read_text(encoding="utf-8")

    assert rendered.startswith(chr(96) * 4 + "text\n")
    assert source in rendered


def test_txt_to_csv_preserves_rows_and_escapes_commas(tmp_path):
    source = 'plain line\ncontains,comma\n"quoted"\n'
    _, output = _convert(
        tmp_path,
        "notes.txt",
        source.encode(),
        "notes.csv",
    )

    assert output.read_text(encoding="utf-8") == (
        'text\nplain line\n"contains,comma"\n"""quoted"""\n'
    )


def test_markdown_to_txt_handles_myanmar_links_lists_and_code_blocks(tmp_path):
    fence = chr(96) * 3
    source = (
        "# ခေါင်းစဉ်\n"
        "\n"
        "ဤသည် **မြန်မာစာ** နှင့် [OpenAI](https://example.com) ဖြစ်သည်။\n"
        "- အချက်တစ်\n"
        "- " + chr(96) + "inline code" + chr(96) + "\n"
        "\n"
        + fence + "python\n"
        + "# do not strip this code comment\n"
        + "print('hello')\n"
        + fence + "\n"
    )
    _, output = _convert(
        tmp_path,
        "notes.md",
        source.encode(),
        "notes.txt",
    )
    rendered = output.read_text(encoding="utf-8")

    assert "ခေါင်းစဉ်" in rendered
    assert "မြန်မာစာ" in rendered
    assert "OpenAI (https://example.com)" in rendered
    assert "အချက်တစ်" in rendered
    assert "inline code" in rendered
    assert "# do not strip this code comment" in rendered
    assert fence not in rendered


def test_csv_to_markdown_escapes_pipes_and_pads_rows(tmp_path):
    source = "Name,Note\nAung,မြန်မာ | English\nSecond\n"
    _, output = _convert(
        tmp_path,
        "data.csv",
        source.encode(),
        "data.md",
    )
    rendered = output.read_text(encoding="utf-8")

    assert "| Name | Note |" in rendered
    assert "| --- | --- |" in rendered
    assert r"မြန်မာ \| English" in rendered
    assert "| Second |  |" in rendered


def test_csv_to_txt_is_tab_separated_and_quoted(tmp_path):
    source = 'a,b\n"cell\twith tab",two\n'
    _, output = _convert(
        tmp_path,
        "data.csv",
        source.encode(),
        "data.txt",
    )

    assert output.read_text(encoding="utf-8") == (
        'a\tb\n"cell\twith tab"\ttwo\n'
    )


def test_text_engine_rejects_invalid_utf8_without_modifying_source(tmp_path):
    source = tmp_path / "invalid.txt"
    original = b"\xff\xfe\xfa"
    source.write_bytes(original)

    with pytest.raises(ConversionError, match="valid UTF-8"):
        TextConversionEngine().convert(
            ConversionRequest(source, tmp_path / "out.md")
        )

    assert source.read_bytes() == original
    assert not (tmp_path / "out.md").exists()


def test_text_engine_rejects_existing_output_without_overwrite(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")
    output = tmp_path / "output.md"
    output.write_text("keep this", encoding="utf-8")

    with pytest.raises(OutputExistsError):
        TextConversionEngine().convert(ConversionRequest(source, output))

    assert output.read_text(encoding="utf-8") == "keep this"


def test_text_engine_rejects_unsupported_markdown_to_csv(tmp_path):
    source = tmp_path / "source.md"
    source.write_text("# heading", encoding="utf-8")

    with pytest.raises(ConversionError, match="not supported"):
        TextConversionEngine().convert(
            ConversionRequest(source, tmp_path / "output.csv")
        )


def test_text_engine_rejects_unknown_options(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")

    with pytest.raises(ConversionError, match="no optional settings"):
        TextConversionEngine().convert(
            ConversionRequest(
                source,
                tmp_path / "output.md",
                options={"encoding": "guess"},
            )
        )


def test_text_engine_checks_cancellation_before_work(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")
    called = {"count": 0}

    def cancel():
        called["count"] += 1
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        TextConversionEngine().convert(
            ConversionRequest(
                source,
                tmp_path / "output.md",
                cancellation_check=cancel,
            )
        )

    assert called["count"] == 1
    assert not (tmp_path / "output.md").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink fixture semantics")
def test_text_engine_rejects_symlink_input(tmp_path):
    original = tmp_path / "original.txt"
    original.write_text("private content", encoding="utf-8")
    link = tmp_path / "linked.txt"
    try:
        link.symlink_to(original)
    except OSError:
        pytest.skip("Symlink creation is not permitted")

    with pytest.raises(ConversionError, match="non-link"):
        TextConversionEngine().convert(
            ConversionRequest(link, tmp_path / "out.md")
        )
    assert original.read_text(encoding="utf-8") == "private content"
