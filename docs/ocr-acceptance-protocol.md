# Myanmar / English OCR acceptance protocol

**Protocol:** IUC-OCR-ACCEPT-3.0.0 / revision 1.0.0
**Status:** evaluation procedure; production thresholds are not yet approved
**Scope:** locally evaluated image OCR and searchable-PDF OCR using the bundled Tesseract runtime

## 1. Privacy and data handling

- Real railway, customer, staff, licence, shipment, wagon, finance or other business records must not be committed to this public repository.
- Use only synthetic fixtures in public CI. A real-world corpus stays in an owner-controlled, access-restricted local directory.
- Obtain permission from the document owner before using a real record. Remove names, addresses, licence numbers, account identifiers, signatures, phone numbers and unrelated sensitive fields where redaction does not invalidate the recognition task.
- Do not upload source scans, ground-truth transcripts, OCR output or evaluation reports to public issue trackers, CI artifacts, online OCR services or cloud storage as part of this workflow.
- The evaluator writes metrics and case identifiers only. It does not put recognized text or ground-truth text in its JSON report. OCR output is kept in a private temporary directory and removed when the process exits.
- Evaluation reports can still disclose document categories, image sizes, error rates and internal case identifiers. Treat reports as controlled business information.

## 2. Local corpus layout

Create a private folder on the evaluation machine. The manifest is UTF-8 JSON, schema version 1. Paths must be relative to the manifest directory and must not contain parent traversal, absolute paths, symlinks or reparse points.

Example manifest for a synthetic or explicitly authorized local evaluation:

~~~json
{
  "schema_version": 1,
  "name": "myanmar-office-pilot",
  "synthetic": false,
  "consent_confirmed": true,
  "data_classification": "sensitive_local",
  "cases": [
    {
      "id": "scan-001",
      "image": "images/scan-001.png",
      "ground_truth": "ground-truth/scan-001.txt",
      "language": "mya",
      "psm": 11,
      "timeout_seconds": 180
    },
    {
      "id": "scan-002",
      "image": "images/scan-002.jpg",
      "ground_truth": "ground-truth/scan-002.txt",
      "language": "eng+mya",
      "psm": 6,
      "timeout_seconds": 180
    }
  ]
}
~~~

Allowed language values are eng, mya and eng+mya. Supported PSM values are 1, 3, 4, 5, 6, 7, 11, 12 and 13. The default project UI mode is PSM 11, but a reviewer should retain the mode that matches the document layout rather than assuming one mode is universally best.

## 3. Corpus composition and ground truth

Build a representative, consented set that covers the workflows intended for acceptance. Record the document category, source quality and language mix outside the public repository. Include, where available:

- clean printed Myanmar office text and mixed Myanmar/English pages;
- Pyidaungsu Regular/Bold and Pyidaungsu Numbers glyph coverage;
- Myanmar numerals, dates, quantities, totals and tabular/statistical layouts;
- low-resolution, skewed, faded, photocopied or compressed scans that occur in normal use;
- English-only and Myanmar-only cases as well as mixed-language cases;
- different page orientations and multi-page scanned PDFs.

Ground truth must be transcribed from the source scan, not corrected from the OCR output. A second reviewer should verify the transcript for release-critical records. Keep ambiguous glyphs or unreadable regions marked in the local review log; do not silently guess them.

Use the same image preprocessing and supported language settings that the intended users will have. Document any excluded image-quality category rather than hiding it from the result.

## 4. Metrics and review

The evaluator reports per-case and pooled Character Error Rate (CER), whitespace-tokenized Word Error Rate (WER), expected/recognized character and word counts, exact edit distances, runtime and failed cases. Pooled rates are calculated from summed edit distances and denominators rather than rounded per-case rates.

- CER is the primary automatic regression metric for Myanmar text.
- WER is useful for English and as a coarse supplementary metric. Whitespace tokenization is not a reliable linguistic segmentation standard for Myanmar prose.
- NFC Unicode normalization is applied before metrics. The evaluator does not rewrite source files, normalize user documents or convert Zawgyi into Unicode.
- Review numerals, amounts, dates, names, abbreviations, punctuation and table reading order separately. A low CER cannot prove that a monetary amount or licence identifier is semantically correct.
- Report per-document results as well as the pooled result; do not allow one long page to conceal a failure on a short but operationally important page.
- A reviewer must inspect the actual searchable PDF visually and verify page order, text presence on each page, text-layer position/alignment and copy/search behavior. Extractable Unicode alone is insufficient.

Do not adopt a production CER/WER pass threshold before the pilot corpus is reviewed. First establish a baseline on the approved corpus, agree the allowable error by document category and operational consequence, then record the numeric thresholds and reviewer sign-off in a controlled acceptance report. High-risk fields such as amounts, dates, licence identifiers and wagon/container identifiers may require exact-field verification independent of the overall CER.

## 5. Run the local evaluator

Install the project development/desktop dependencies and build or obtain the verified application OCR runtime. Point the OCR runtime argument at the runtime folder containing tesseract.exe, tessdata and runtime-manifest.json.

~~~powershell
python scripts/evaluate_ocr_corpus.py --manifest "D:\Private-IUC-OCR\corpus.json" --ocr-runtime "D:\IUC-build\ocr-runtime" --report "D:\Private-IUC-OCR\evaluation-report.json"
~~~

The output report is created exclusively; an existing report is not overwritten. A failed case makes the command return a non-zero exit code. The report contains metrics and case identifiers only, not recognized text or ground-truth content.

For synthetic local fixtures the synthetic field is true. For a real or redacted corpus, set synthetic to false, explicitly set consent_confirmed to true, and select data_classification as redacted or sensitive_local. The flag is an operator attestation, not legal advice or proof of consent.

## 6. Acceptance record

Before a production OCR claim is made, the release record must include:

- the exact IUC commit SHA, packaged runtime manifest/version and traineddata variants;
- the corpus manifest version and a private inventory of evaluated page categories;
- agreed CER/WER thresholds, per-case results and failed-case dispositions;
- human reviewer identities/roles and the date of ground-truth verification;
- visual review of Myanmar font glyphs, numerals, reading order and searchable-PDF text alignment;
- limitations, excluded image-quality conditions and any exact-field manual checks;
- confirmation that no source record or recognized text was published with the public build.

The five-case synthetic Pyidaungsu corpus in tests/assets/ocr/corpus.json remains a deterministic regression fixture only. It is not the real-document corpus and does not authorize a production accuracy claim.
