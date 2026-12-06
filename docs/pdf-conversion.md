# PDF conversion and document tools

## Libraries

- **pypdf 7.2.0** — PDF document structure, page selection, splitting, merging and lossless structural optimization.
- **pypdfium2 5.15.2** — PDFium rendering for PDF-to-image.
- **Pillow 13.0.0** — image decoding and image-to-PDF creation.

These exact versions are pinned in the desktop dependency extra. pypdf is BSD-3-Clause. pypdfium2 is offered under Apache-2.0 / BSD-3-Clause terms; its wheel also bundles PDFium and third-party binary dependencies whose notices must be shipped with binary distributions. The exact build's license files must be included in the Windows installer and release bundle. See the project licensing notes and upstream documentation:
- https://pypi.org/project/pypdf/
- https://pypi.org/project/pypdfium2/
- https://pypdfium2-team.github.io/pypdfium2/readme.html
- https://pypdf.readthedocs.io/en/stable/user/security.html

## Supported operations

| Input | Output | Operation | Result |
|---|---|---|---|
| PDF | ZIP | `render` | Selected pages rendered to PNG/JPEG/WEBP images plus manifest |
| PDF | ZIP | `split` | One PDF per selected page plus manifest |
| PDF | PDF | `extract` | One PDF containing the selected page range |
| PDF | PDF | `merge` | Multiple validated PDFs merged in supplied order |
| PDF | PDF | `compress` | Lossless content-stream compression and duplicate/unreferenced object cleanup |
| Raster images | PDF | `images_to_pdf` | One PDF page per supplied image, in supplied order |

PDF render and split multi-file outputs are packaged in a ZIP so the existing
single-output publication service can verify and atomically publish one result.
Page numbers in options and manifests are one-based and inclusive.

## Safety limits

- Every input is validated and copied into a private snapshot before an engine sees it.
- The conversion service allows at most 51 files and 1 GiB combined source bytes per request.
- pypdf reader object recovery and cross-reference entry limits remain at their secure defaults / explicit finite limits.
- PDF processing is limited to 2,000 pages per source and 2,000 pages in a merged output.
- PDF render/split archives are limited to 500 selected pages.
- Rendering defaults to 150 DPI and accepts 72–300 DPI.
- A rendered page is limited to 40 million pixels and 20,000 pixels per dimension; a single render request is limited to 150 million total pixels.
- Image-to-PDF accepts single-frame raster inputs only, with a 40 million pixel per-image limit and 100 million combined pixels.
- Passwords are accepted as per-request options only and are not written to logs or settings by the engine.
- The output is re-opened and checked for the expected page count or ZIP integrity before the conversion service publishes it.
- Existing output files are not replaced on Windows. Choose a new output filename.

## Compression behavior

PDF compression is lossless. It compresses page content streams and removes
identical or unreferenced objects where pypdf can safely identify them. It does
not downsample or recompress embedded images. The resulting file may be larger
than the source for some PDFs; the application must report actual before/after
sizes rather than promise a fixed reduction.

## Compatibility notes

- Rendered pages are delivered as ZIP archives, with one image per selected page.
- Split pages are delivered as ZIP archives, with one single-page PDF per selected page.
- Password-protected PDFs require the correct password for each operation.
- Digitally signed PDFs may no longer have valid signatures after rewrite, merge,
  split or compression. The original is preserved; the output is a new document.
- PDF portfolios, JavaScript, embedded files, unusual forms and advanced
  interactive features may not survive all rewrite operations. Verify results
  for business-critical documents before replacing originals.
- The PDF engine does not perform OCR. Image-only/scanned PDFs remain image-based
  after rendering and are not made searchable.
