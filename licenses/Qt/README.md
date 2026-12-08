# Qt for Python licensing decision — LGPLv3

The project owner has selected the LGPLv3 licensing option for the Qt runtime
used by Infinity Universal Converter 3.0.0.

## Selected components and scope

- PySide6-Essentials 6.12.1: LGPL-3.0-only option selected.
- Shiboken6 6.12.1: LGPL-3.0-only option selected.
- Qt shared libraries actually included by the Windows bundle: LGPLv3 only
  where the exact Qt module and binary is available under LGPLv3.
- The application code remains proprietary under the repository root LICENSE.
- A Qt commercial license has not been purchased.
- GPL-only Qt modules are not intentionally selected. The exact module and
  native-binary inventory must be checked for every packaged build.

The PySide6 and Shiboken wheel metadata contains alternative LGPL/GPL license
expressions. The project elects the LGPL-3.0-only option for eligible
components. This election does not convert a GPL-only Qt module into an LGPL
module and is not permission to redistribute an unreviewed binary set.

## Rights that must remain available

The application uses a PyInstaller one-folder package so Qt shared libraries
remain separate runtime files. Recipients must be able to replace or modify
the LGPL-covered libraries and run the resulting relinked application.
No application mechanism or proprietary term may block those LGPL rights.

The matching complete corresponding source for the exact Qt, PySide and
Shiboken releases, including applicable modifications and required build
materials, must be provided with the distribution or made available through
a legally sufficient written offer. A source bundle must match the binaries
in the same release.

The full LGPL-3.0-only license text, a prominent Qt/PySide notice, the source
offer and all exact third-party notices are included in the distribution
materials. These files are not by themselves legal clearance.

## Source references

- Qt licensing obligations:
  https://www.qt.io/development/open-source-lgpl-obligations
- Qt for Python licensing:
  https://doc.qt.io/qtforpython-6/licenses.html
- Qt 6.12.1 source archive:
  https://download.qt.io/official_releases/qt/6.12/6.12.1/single/qt-everywhere-src-6.12.1.tar.xz
- PySide / Shiboken 6.12.1 source archive:
  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz

## Current status

The LGPLv3 route is selected, but redistribution is not yet legally cleared.
The exact Qt DLL/plugin/module inventory, Windows modified-library replacement
test, corresponding-source delivery and independent legal review remain
release blockers. See docs/qt-lgplv3-compliance.md.
