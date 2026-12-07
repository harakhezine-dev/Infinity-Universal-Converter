# Pyidaungsu OCR reference fonts

These three original font files are used to render synthetic OCR regression
fixtures and are also bundled unchanged in the Windows application runtime
under its private `fonts` directory for in-process Qt glyph rendering. They
are registered only with the running Qt process; the installer does not add
fonts to the Windows system font directory or registry:

- Pyidaungsu 2.5.3 Regular
- Pyidaungsu 2.5.3 Bold
- Pyidaungsu 2.5.3 Numbers

The Myanmar Unicode Migration / Myanmar Computer Federation font page lists
these exact 2.5.3 font variants and states that Pyidaungsu is licensed under
the SIL Open Font License (OFL). The full OFL-1.1 text is included in
`OFL-1.1.txt`.

Official reference:
https://mmunicode.org.mm/fonts/
https://mcf.org.mm/pyidaungsu-font

The source font files remain unmodified. Their Git blob identifiers are pinned
in `scripts/prepare_ocr_reference_corpus.py`; the corpus preparation step
verifies them before generating reference PNG files. Pyidaungsu and MCF
attribution/trademark references are retained in the source and in the packaged Pyidaungsu license-notice directory.
