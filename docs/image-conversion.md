# Built-in raster image conversion

## Engine

- ID: `pillow-raster`
- Implementation: `app/engines/image/conversion.py`
- Registration: `create_default_engine_registry()`
- Orchestration: `ConversionService`
- Runtime dependency: Pillow 13.0.0 (pinned in the desktop extra)

## Supported formats

| Format | Input | Output |
|---|---:|---:|
| PNG | Yes | Yes |
| JPEG (.jpg / .jpeg) | Yes | Yes |
| WEBP | Yes | Yes |
| BMP | Yes | Yes |
| TIFF (.tif / .tiff) | Yes | Yes |

Other formats, including GIF, HEIC/HEIF, RAW camera formats and PDF, are not
supported by this engine.

## Safety and data handling

- The secure conversion service snapshots and validates the source before the
  engine decodes it.
- The decoder format must match the source extension.
- Images larger than 40,000,000 pixels are rejected before full pixel decoding.
- Pillow decompression-bomb warnings/errors are treated as conversion failures.
- Multi-frame images and multi-page TIFFs require an explicit non-negative
  `frame_index`. A single selected frame/page is written to the output.
- Output paths must be regular files; an existing output is refused unless the
  request explicitly allows overwrite. The service remains responsible for
  final publication and platform-specific overwrite policy.
- EXIF/XMP and unrelated metadata are not copied. EXIF orientation is applied
  to the pixels before saving.
- JPEG/BMP cannot preserve alpha in this workflow. Transparent pixels are
  composited on white by default or a supplied `#RRGGBB` background.
- Source files are never modified. Conversions run on private input snapshots
  and private staging output paths.

## Supported options

| Option | Applies to | Default | Validation |
|---|---|---|---|
| `quality` | JPEG, WEBP | 90 | Integer 1–100 |
| `background` | JPEG, BMP | `#FFFFFF` | Hex `#RRGGBB` |
| `lossless` | WEBP | `false` | Boolean |
| `frame_index` | Multi-frame inputs | Required for multiple frames | Non-negative integer within frame count |

Unknown or format-inapplicable options are rejected.

## Dependency and licensing

Pillow 13.0.0 is pinned for reproducible desktop builds. PyPI identifies the
release license expression as MIT-CMU and lists Python 3.12 support. Include the
Pillow copyright/license notice in the final third-party notices inventory.
See the [Pillow package](https://pypi.org/project/pillow/) and
[Pillow Python support documentation](https://pillow.readthedocs.io/en/stable/installation/python-support.html).


## Desktop workflow

The PySide6 image workflow is exposed through `MainWindow` and
`ImageConversionBatchWorker`.

1. Add local image files using the picker or drag-and-drop.
2. Choose an output directory and raster output format.
3. Configure JPEG/WEBP quality, JPEG/BMP background, WEBP lossless mode, or
   explicitly select a frame/page index for multi-frame inputs.
4. Start the batch. Jobs execute sequentially on Qt's global thread pool, not
   on the GUI thread.
5. Observe per-file queued/running/completed/failed/cancelled status and batch
   completion count. The progress bar represents completed files, not guessed
   decoder percentage.
6. Cancel requests are cooperative. The engine checks the token around
   decoding and encoding stages and the service checks again before publishing.

A cancellation request cannot interrupt an individual Pillow C-level decode or
encode operation while that call is executing. It is observed at the next
cooperative checkpoint; cancelled staged output is not published. As with other
cooperative systems, a request arriving after the final pre-publication check may
be too late to stop a commit already in progress, in which case the job completes
and reports the committed output rather than being retroactively marked cancelled.
