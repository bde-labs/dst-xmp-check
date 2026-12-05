# dst-xmp-check

Check synthetic XMP files for IPTC Digital Source Type and 2025.1 AI field shape.

[![Checks](https://github.com/bde-labs/dst-xmp-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/dst-xmp-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/dst-xmp-check dst-xmp-check path/to/file.xmp

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/dst-xmp-check
dst-xmp-check path/to/file.xmp

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/dst-xmp-check.git && cd dst-xmp-check
python3 -B -m dst_xmp_check samples/valid.xmp
```

`samples/valid.xmp` exits 0 and prints nothing. A warning sample also exits 0:

```
samples/warnings.xmp dst-value warning: C2PA-specific value, not in the IPTC vocabulary (found 'http://c2pa.org/digitalsourcetype/empty'; expected an IPTC URI under http://cv.iptc.org/newscodes/digitalsourcetype/)
```

An offline engineering demo for synthetic XMP data. It is not legal advice and is not an AI detector. A clean pass checks label shape only and does not prove how an image was made.

## Use

```
python3 -B -m dst_xmp_check [--json] FILE...
```

Run that command from this directory. Use `-` for standard input. Exit status is 0 for no errors, 1 for lint errors, and 2 for invalid input or command-line usage.

The linter checks the IPTC Extension namespace, Digital Source Type values, and the 2025.1 AI fields. It does not read images or fetch resources. Warnings and informational findings do not fail the check.

IPTC NewsCodes Digital Source Type, © IPTC, CC BY 4.0, https://cv.iptc.org/newscodes/digitalsourcetype (release 2024-10-23)

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/dst-xmp-check/issues) or start a [discussion](https://github.com/bde-labs/dst-xmp-check/discussions). Run `bash check` from the repository root to verify all tests offline.
