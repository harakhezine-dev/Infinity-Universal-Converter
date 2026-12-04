"""Application entry point."""

from __future__ import annotations

from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    from app.ui.application import run

    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
