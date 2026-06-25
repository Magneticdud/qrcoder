# qrcoder

Generate individual, print-ready **QR code PDFs** from a CSV file.

Each row of the CSV becomes one vector PDF, sized to an exact final physical
dimension and grouped on disk by how many copies you need to print. Built for a
copy-shop workflow: run one command, answer two questions, send the `output/`
folders to the printer.

## Features

- **Vector PDFs** — sharp at any print scale (uses [segno](https://segno.readthedocs.io/)).
- **Exact physical size** — you give millimeters, you get that size (quiet zone included).
- **Organized output** — PDFs are grouped into subfolders by copy count.
- **Merged mode** — with `--merge`, get one multi-page PDF per copy count instead of many files.
- **Interactive or scripted** — pass arguments, or let it prompt you.

## Requirements

- Python 3.8+
- [`segno`](https://pypi.org/project/segno/) — QR rendering
- [`pypdf`](https://pypi.org/project/pypdf/) — merging pages in `--merge` mode

## Installation

```bash
python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

Fully interactive (it lists the CSV files in the current directory and asks for a size):

```bash
python generate.py
```

Or pass the CSV and size directly (skips the prompts):

```bash
python generate.py qrcode.csv --size 30
```

### Options

| Option           | Description                                                        |
| ---------------- | ------------------------------------------------------------------ |
| `csv` (position) | Path to the CSV file. If omitted, you're asked to pick one.        |
| `-s`, `--size`   | Final QR size in mm (quiet zone included). Prompted if omitted.    |
| `-o`, `--output` | Output directory (default `output`).                               |
| `-m`, `--merge`  | One multi-page PDF per copy count (one QR per page) instead of individual files. |

## CSV format

The CSV must have a **header row** and **two columns, in this order**:

| Column | Meaning              |
| ------ | -------------------- |
| 0      | Number of copies to print |
| 1      | URL to encode        |

Column positions are fixed — the header names are ignored. Example:

```csv
"Numero QR Code da stampare","URL QR CODE"
1,"https://example.com"
3,"https://example.org"
```

Rows with a missing URL, a non-integer copy count, or fewer than two columns are
skipped with a message.

## Output

One PDF per row, named `qr_<row>.pdf`, placed in a subfolder named after the
copy count:

```
output/
├── copie_1/
│   ├── qr_0001.pdf
│   └── ...
└── copie_3/
    └── qr_0002.pdf
```

`copie_3/` means "print every file in here 3 times." One PDF per unique URL — the
copy count tells you how many to run, it does not duplicate the file.

### Merged mode (`--merge`)

```bash
python generate.py qrcode.csv --size 30 --merge
```

Instead of individual files, you get **one multi-page PDF per copy count**, with
one QR per page:

```
output/
├── copie_1.pdf   (one page per 1-copy URL)
├── copie_2.pdf   (one page per 2-copy URL)
└── copie_3.pdf   (one page per 3-copy URL)
```

Send each file to the printer with that many copies — e.g. print `copie_3.pdf`
3 times. As with the default mode, pages are not duplicated inside the file.

## AI use disclaimer

Parts of this project (code and documentation) were written with the assistance
of an AI coding tool. The output has been reviewed by a human, but you should
review and test it yourself before relying on it in production. No warranty is
provided — see the license below.

## License

This project is licensed under the **GNU General Public License v3.0**.
See the [`LICENSE`](LICENSE) file for the full text.
