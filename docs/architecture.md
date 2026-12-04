# Phase 2 — Core Architecture

## Design boundaries

- `app/core`: application paths, validated settings, logging, and shared errors.
- `app/engines`: conversion request/result contracts and explicit engine registration.
- `app/services`: conversion orchestration; UI code must not perform conversions directly.
- `app/ui`: PySide6 desktop shell and application lifecycle.
- `tests/unit`: deterministic tests for settings, engine selection, orchestration, and GUI startup.

## Runtime principles

1. The application is offline-first. No cloud inference, remote conversion API, telemetry, or network request is part of the core.
2. Myanmar (`my`) is the default interface language. English (`en`) is available as a preference.
3. Preferences are stored as UTF-8 JSON beneath the per-user application data directory. Saves use a temporary file and atomic replace.
4. Logs rotate and are stored locally. Do not log file contents, OCR text, credentials, or other document data.
5. Conversion engines are isolated behind `BaseConversionEngine`. A service chooses exactly one compatible engine and validates its output.
6. Existing outputs are not overwritten unless the request explicitly sets `overwrite=True`.
7. No concrete PDF, image, Office, or OCR engine is claimed to exist in this phase. Those are added and tested in later phases.

## Current desktop shell

The PySide6 window currently supports selecting files and displaying the selected paths. It does not yet convert files. Conversion actions will only be added after the relevant engine is implemented and covered by tests.

## Dependencies and licensing

The desktop extra pins PySide6 6.12.1 for reproducible CI. PySide6 is available under LGPL/GPL and commercial licensing choices. Before redistribution, the project must include the required notices and license texts, preserve applicable LGPL rights (including replacement/relinking requirements where applicable), and audit every Qt module and bundled binary. “Free to download” does not remove redistribution obligations.
