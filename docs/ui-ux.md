# Workspace UI and interaction design

## Interaction principles

- Preserve the existing five-workflow model: Image, PDF, Office, OCR and History.
- Make every primary workflow reachable by keyboard as well as pointer.
- Keep conversion work local and visible; shortcuts never bypass validation, job state, cancellation or output safety checks.
- Use restrained motion to clarify navigation rather than delay it. Page changes use a short opacity transition; progress continues to use an interruptible eased animation.
- Keep commands searchable from one palette so power users do not need to remember every page or toolbar location.

## Keyboard map

| Shortcut | Action |
|---|---|
| Ctrl+1…Ctrl+5 | Switch between the five workspace pages |
| Ctrl+K | Open searchable Command Palette |
| Ctrl+O | Add files to the current converter |
| Ctrl+Enter / Ctrl+Return | Start the current workflow (refresh History on History page) |
| Ctrl+Shift+X | Request cancellation for the active workflow |
| F5 | Refresh local conversion History |

The Command Palette exposes navigation, add-file, start/cancel, History refresh and theme commands. It filters by command name, category, description and shortcut. A selected command is executed only after the dialog is accepted.


## Conversion history

- History is stored in the local SQLite database. It stores job metadata only, not source contents, OCR text, conversion options or PDF passwords.
- Search matches job ID, input/output paths, additional input paths, progress message and error summary. The status selector can independently filter Pending, Running, Completed, Failed and Cancelled records.
- Age-based retention is opt-in. Zero means disabled; a positive day count removes only terminal records older than the configured age. Pending and Running jobs are never removed by age or count retention.
- Open output and open containing folder are explicit user actions. The UI disables them for missing targets and rejects symlink or Windows reparse-point components anywhere in the selected output path; the host operating system handles the selected location.
- CSV export contains paths and error metadata. Treat exported CSV as sensitive local metadata.

## Motion and accessibility

- Tab transitions use a 150 ms OutCubic opacity fade through the reusable `AnimatedTabWidget`.
- A running transition is stopped and cleaned up when the user changes pages rapidly.
- A persistent Myanmar/English **Reduce motion** preference disables page transitions and progress interpolation across Image, PDF, Office and OCR workspaces.
- Enabling the preference immediately interrupts and cleans up any active animation; the setting is stored with the other local preferences.
- Tabs expose tooltips, What’s This text and accessible names.
- The tab bar remains fixed and uses scroll buttons when the window is narrow.
- The command list exposes accessible names and tooltips; Escape closes the dialog, Enter accepts the current result.

## Validation

UI smoke tests cover shortcut routing, tab accessibility, interrupted transitions, reduced-motion persistence and startup restoration across all workspaces, progress-animation bypass, command filtering, empty search results and action dispatch. Packaged Windows visual review and keyboard-only acceptance on Windows 10/11 remain release gates.
