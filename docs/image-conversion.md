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
