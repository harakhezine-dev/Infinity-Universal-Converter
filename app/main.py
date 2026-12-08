"""Application entry point."""

from __future__ import annotations

import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """Run IUC or its deployment smoke-test mode."""
    arguments = list(argv) if argv is not None else sys.argv[1:]
    if arguments == ["--smoke-test"]:
        from app.diagnostics.package_smoke import run as run_package_smoke_test

        return run_package_smoke_test()

    from app.ui.application import run

    return run(argv)


if __name__ == "__main__":
    from multiprocessing import freeze_support

    freeze_support()
    raise SystemExit(main())
