# Windows application identity and branding

The application identity is centralized in `app/core/identity.py`.

| Surface | Required identity |
|---|---|
| Windows executable | `IUC.exe` |
| Desktop shortcut label | `IUC` |
| Installer output | `IUC-Setup.exe` |
| Qt application name | `IUC` |
| Qt display name | `Infinity Universal Converter` |
| Main interface heading | `Infinity Universal Converter` |
| Per-user data directory | `InfinityUniversalConverter` |

The application uses a bundled scalable icon at `app/assets/iuc.svg`; the Qt application and main window load it when available. The icon uses the Infinity mark on a dark blue tile with cyan/blue/violet gradients.

The binary and shortcut names are packaging requirements. They are not inferred
from the Qt window title. The future Windows packaging configuration must consume
the constants in `app/core/identity.py` and create the shortcut with the exact
label `IUC`.

## Upgrade and migration safety

- Do not remove the previous Universal PDF Image Converter while IUC is still
  under development or before a replacement Windows build is verified.
- Do not delete the previous application's private repository, source tree,
  user-selected files, output folders, or backups as part of uninstall.
- Before replacing the old application, verify IUC launches on Windows 10/11,
  performs the required real conversions, and retains output files after restart.
- Preserve the old application's user data until the owner confirms that it has
  been backed up or is no longer needed.
- IUC stores its own preferences under the stable `InfinityUniversalConverter`
  per-user directory; future installers must not target or clean the old
  application's data paths.

A final installer must be tested for install, Desktop shortcut creation,
application launch, upgrade/reinstall, uninstall behavior, and preservation of
user-created output documents. No old application or user data should be
automatically deleted by an IUC installer.
