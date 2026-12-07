# Pyidaungsu OCR reference fonts

These three fonts are used only to render synthetic OCR regression fixtures.
They are not copied into the installed application's runtime:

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
attribution/trademark references are retained for the test-only assets.
