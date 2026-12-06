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


## Desktop PDF Tools workflow

The PDF Tools tab is implemented in `app/ui/pdf_panel.py` and uses the shared
`JobManager`, `ConversionService` and Qt background worker.

1. Add PDF files or raster images using the file picker or drag-and-drop.
2. Choose one operation:
   - PDF → Images (ZIP)
   - PDF → Split pages (ZIP)
   - PDF → Extract pages
   - PDF → Merge files
   - PDF → Optimize (lossless)
   - Images → Multi-page PDF
3. Choose an output folder.
4. For render/split/extract, optionally choose a one-based inclusive page range.
   Leave “All pages” selected to process the entire document.
5. For PDF rendering, choose DPI (72–300), output image format (PNG/JPEG/WEBP)
   and quality where applicable.
6. For image-to-PDF, choose DPI, JPEG encoding quality where applicable, and
   the background used to flatten transparency.
7. Enter a password only when the source PDF requires one. The password is not
   written to settings or the job record. It is passed as a per-run in-memory
   option, the input field is cleared as the worker starts, and the worker
   clears its transient option mappings after processing.
8. Start the operation. Jobs run on the shared Qt thread pool; per-file
   statuses and processed-job progress are shown in the tab.
9. Cancel requests are cooperative and are observed by the conversion service
   and engine between processing stages.

Merge and images-to-PDF combine the files in the order shown in the queue.
Each operation writes a new, uniquely named output instead of silently
overwriting an existing file. Render and split produce a ZIP package because
the current publication service commits one verified output file per job.

For lossless optimization the UI reports the actual source and output sizes.
A smaller output is not guaranteed; the optimized file can be larger.


The MainWindow owns one dedicated `QThreadPool` shared by both the Image
Converter and PDF Tools tabs. Its maximum thread count is one, so large PDF
rendering and image batches do not execute concurrently and compete for memory.
Each worker still processes its own batch sequentially and the GUI remains
responsive.
