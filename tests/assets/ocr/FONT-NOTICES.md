# Pyidaungsu OCR reference fonts

These unmodified font files are used as OCR test-corpus fixtures and are
also copied into the Windows application bundle for in-process Qt rendering.
They are not installed into the user's system font directory or registry.
The installer retains the complete OFL 1.1 text and attribution notices.

| File | Font metadata copyright | Upstream Git blob |
|---|---|---|
| Pyidaungsu-2.5.3_Regular.ttf | Copyright (c) 2014 by MCF. All rights reserved. | `fbea7504343083ae069bbb42f2b0e8b6d944534f` |
| Pyidaungsu-2.5.3_Bold.ttf | Copyright (c) 2016 by MCF. All rights reserved. | `87f2f157fcd5744727d2fc1855bdf0d8afc0799e` |
| Pyidaungsu-2.5.3_Numbers.ttf | Copyright (c) 2014 by MCF. All rights reserved. | `0057b0b0e23d7f2de69245aa67f312750bfa5731` |

The official Myanmar Unicode Migration font page identifies Pyidaungsu as
licensed under the SIL Open Font License. The font metadata identifies MCF
as copyright holder and identifies Pyidaungsu as an MCF trademark. The
matching copyright lines and the complete OFL 1.1 text are preserved in
[OFL.txt](OFL.txt).

Sources:

- Myanmar Unicode Migration: https://mmunicode.org.mm/fonts/
- Myanmar Computer Federation download page:
  https://mcf.org.mm/pyidaungsu-font
- Original MCF NLP font repository:
  https://github.com/mcfnlp/Pyidaungsu/tree/master/Pyidaungsu2.5.3/Release
- OFL 1.1 official text: https://openfontlicense.org/open-font-license-official-text/

The three TTF files are unmodified. Their SHA-1 Git object identifiers are
pinned in `scripts/prepare_ocr_reference_corpus.py` and checked before
rendering. Do not alter, subset, rename, or repackage these font binaries
without a separate review of the OFL and font-name metadata.
