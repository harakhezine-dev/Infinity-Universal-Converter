# Native engine worker-process isolation

**Scope:** IUC 3.0.0 Gate 3  
**Status:** implementation added; platform CI and clean-machine acceptance required.

## Execution boundary

Built-in engines run in disposable child processes using the multiprocessing
spawn method. The parent ConversionService retains input snapshotting, output
staging, validation, verification and atomic publication. A child receives
only an allow-listed engine ID, private snapshot paths and bounded
JSON-compatible options. Password-bearing options travel over multiprocessing
IPC, never command-line arguments or job history. Arbitrary plugin engines
cannot be selected by this worker entry point.

## Process controls

POSIX workers create a new session and apply RLIMIT_AS (3 GiB), RLIMIT_CPU
(1,800 seconds), RLIMIT_FSIZE (1 GiB) and RLIMIT_NOFILE (128). Windows workers
must be assigned to a Job Object with per-process memory and CPU-time limits
and KILL_ON_JOB_CLOSE. A startup Event prevents the child from importing or
executing any engine until the parent has attached that Job Object. If Windows
resource containment cannot be established, the conversion fails closed.

The parent polls the existing cancellation callback. Cancellation and wall
timeout terminate the process tree, escalating from graceful termination to
hard kill. OCR retains its additional Tesseract process-tree containment.

## Acceptance still required

- Ubuntu and Windows CI against the exact branch head.
- Exercise timeout, cancellation, process-tree cleanup and resource-limit
  failure on both operating systems.
- Verify frozen PyInstaller child startup and bundled runtime discovery.
- Real PDF merge tests for encrypted, malformed, oversized and page-limit
  boundary inputs.
- Clean Windows 10/11 offline acceptance.

Unit tests alone do not close Gate 3.
