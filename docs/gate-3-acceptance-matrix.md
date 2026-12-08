# Gate 3A — native worker isolation acceptance matrix

**Scope:** IUC 3.0.0 public repository, PR #13
**Implementation branch:** `feature/gate-3-native-worker-isolation`
**Evidence policy:** every PASS must identify the exact tested commit and a
retrievable GitHub Actions run, artifact, or Windows client evidence record.
A code review, mocked unit test, or workflow still in progress is not a PASS.

## Evidence matrix

| Acceptance item | Required evidence | Current evidence | Status |
|---|---|---|---|
| Ubuntu CI | Exact-head compile, dependency audit, OCR diagnostics and full pytest | Commit `aa99c49900d4884103bf0e8c85aaf09caed9fc84e72eef5a77320c7932e2fbc4`; CI run #483, Ubuntu job success | PASS — hosted CI |
| Windows CI | Exact-head compile, dependency audit, OCR diagnostics and full pytest | Same commit; CI run #483, Windows job success | PASS — hosted CI |
| Frozen EXE worker startup | Packaged EXE launched from installer; ConversionService completes at least one built-in conversion through spawn worker; verify output | Windows packaging run #727 still running at matrix preparation; frozen smoke step not yet executed | PENDING |
| Windows timeout | Real Job Object worker exceeds wall timeout; worker and descendants terminate; no output published | No real Windows Job Object timeout evidence recorded | PENDING |
| Windows cancellation | User cancellation reaches parent; Job Object terminates worker tree; no partial output | Existing tests include mocked cancellation path, not real Job Object acceptance | PENDING |
| Windows memory limit | Deliberate bounded allocation exceeds configured worker limit; OS terminates/rejects worker; parent reports failure and cleans staging | Limit configuration is implemented; no controlled Windows exhaustion evidence recorded | PENDING |
| Windows process-tree cleanup | Worker launches a child process; timeout/cancel kills all descendants; verify no process remains | Existing generic worker test does not verify real Windows Job Object descendant cleanup | PENDING |
| PDF merge correctness | Page order, geometry and encrypted multi-input merge | Tests added in `tests/unit/test_pdf_conversion.py`; exact-head CI run #483 passed | PASS — automated tests |
| PDF merge failure recovery | Malformed secondary input fails; no partial final output or staging residue | Regression test added; exact-head CI run #483 passed | PASS — failure regression |
| PDF merge stress | Repeated large/multi-input merge, resource pressure, boundary and crash/cancel recovery | No stress-run evidence or report recorded | PENDING |
| Gate 0 documentation | Support matrix, exclusions, resource ceilings and UI behavior agree with implementation | Matrix reviewed; worker resource row formatting corrected in this PR update | REVIEWED — regression rerun required |
| Gate 1 security contract | Snapshot/staging/publication boundaries, reparse/symlink controls, trusted plugin boundary and process isolation agree | Existing contracts reviewed; release-readiness wording updated to distinguish built-in workers from plugins | REVIEWED — regression rerun required |
| Gate 2 runtime contract | Bundled engines, no first-run downloads, frozen runtime and child-process assumptions agree | Frozen smoke test uses ConversionService; exact packaging result pending | REVIEWED — package evidence pending |

## Exact-head CI record

- Previous tested head: `aa99c49900d4884103bf0e8c85aaf09caed9fc84e72eef5a77320c7932e2fbc4`
- Ubuntu + Windows CI run: [#483](https://github.com/harakhezine-dev/Infinity-Universal-Converter/actions/runs/48079268177)
- Windows packaging run: [#727](https://github.com/harakhezine-dev/Infinity-Universal-Converter/actions/runs/48079267989)
- The documentation corrections in this matrix update create a new commit; the above runs do not validate that subsequent commit. Rerun exact-head CI and packaging before treating the updated documentation as accepted.

## Closure rule

Gate 3A remains OPEN until all PENDING rows have direct evidence and the
updated exact commit has successful Ubuntu CI, Windows CI and frozen Windows
packaging. Real Windows 10/11 client evidence is recorded separately and is
not replaced by hosted Windows Server tests. Do not merge the stacked PR,
create a release tag, or publish artifacts as a consequence of this matrix.
