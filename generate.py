#!/usr/bin/env python3
"""Generate individual, print-ready QR code PDFs from a CSV file.

The CSV is expected to have a header row and two columns, in this order:
    column 0: number of copies to print
    column 1: the URL to encode in the QR code

One vector PDF is produced per CSV row, sized to an exact final physical size,
and saved into a subfolder named after that row's copy count, e.g.:
    output/copie_1/qr_0001.pdf
    output/copie_3/qr_0042.pdf

With --merge, instead of individual files, one multi-page PDF is produced per
copy count, with a single QR per page, named after that count, e.g.:
    output/copie_1.pdf   (one page per 1-copy row)
    output/copie_3.pdf   (one page per 3-copy row)

This file is part of qrcoder. See README.md for the AI-use disclaimer.
Licensed under the GNU General Public License v3.0 (see LICENSE).
"""

import argparse
import csv
import glob
import io
import os
import sys
from collections import defaultdict

import segno
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject

# Width of the quiet zone around the QR, measured in modules. 4 is the spec
# minimum for reliable scanning, and it counts toward the final physical size.
QUIET_ZONE_MODULES = 4

# Error correction level. 'm' (~15% recovery) is a good trade-off between
# robustness and density for small printed labels.
ERROR_LEVEL = "m"

# Points per inch in PDF units, and millimeters per inch, for mm -> pt math.
PT_PER_INCH = 72.0
MM_PER_INCH = 25.4

DEFAULT_SIZE_MM = 30.0
DEFAULT_OUTPUT_DIR = "output"


def choose_csv(cwd: str) -> str:
    """List CSV files in the current directory and let the user pick one."""
    candidates = sorted(glob.glob(os.path.join(cwd, "*.csv")))
    if not candidates:
        sys.exit(f"No .csv files found in {cwd}. Pass one as an argument instead.")
    if len(candidates) == 1:
        only = os.path.basename(candidates[0])
        print(f"Using the only CSV found: {only}")
        return candidates[0]

    print("CSV files in the current directory:")
    for index, path in enumerate(candidates, start=1):
        print(f"  [{index}] {os.path.basename(path)}")

    while True:
        answer = input(f"Which CSV do you want to use? [1-{len(candidates)}]: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(candidates):
            return candidates[int(answer) - 1]
        print("  Please enter a valid number.")


def ask_size_mm() -> float:
    """Prompt for the final QR side length in millimeters."""
    while True:
        answer = input(
            f"Final QR size in mm (quiet zone included) [{DEFAULT_SIZE_MM:g}]: "
        ).strip()
        if not answer:
            return DEFAULT_SIZE_MM
        try:
            value = float(answer.replace(",", "."))
        except ValueError:
            print("  Please enter a number (e.g. 30 or 25.4).")
            continue
        if value <= 0:
            print("  Size must be greater than 0.")
            continue
        return value


def scale_for_size(qr: "segno.QRCode", size_mm: float) -> float:
    """Compute the segno PDF scale so the symbol is exactly size_mm wide."""
    # symbol_size() returns (width, height) in modules including the border.
    modules = qr.symbol_size(border=QUIET_ZONE_MODULES)[0]
    target_points = size_mm * PT_PER_INCH / MM_PER_INCH
    return target_points / modules


def read_rows(csv_path: str):
    """Yield (row_number, copies, url) tuples, skipping the header.

    Column 0 is the copy count, column 1 is the URL (hardcoded positions).
    """
    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        try:
            next(reader)  # discard the header row
        except StopIteration:
            return
        for line_number, fields in enumerate(reader, start=2):
            if len(fields) < 2:
                print(f"  Skipping line {line_number}: fewer than 2 columns.")
                continue
            copies_raw = fields[0].strip()
            url = fields[1].strip()
            if not url:
                print(f"  Skipping line {line_number}: empty URL.")
                continue
            try:
                copies = int(copies_raw)
            except ValueError:
                print(
                    f"  Skipping line {line_number}: copies '{copies_raw}' "
                    "is not an integer."
                )
                continue
            if copies < 1:
                print(f"  Skipping line {line_number}: copies must be >= 1.")
                continue
            yield (line_number - 1, copies, url)


def _add_page_resources(pdf_bytes: bytes) -> bytes:
    """Ensure every page carries a /Resources dictionary.

    segno (and pypdf, which faithfully preserves the omission) leaves the
    /Resources entry off the page object. Lenient viewers substitute an empty
    one, but the strict Adobe-CPSI PDF interpreter used by RIPs such as Mimaki
    RasterLink reads the page's resources while executing its PDFpage routine
    and aborts with "Error: ioerror; OffendingCommand: PDFpage" when it finds
    none. /Resources is a required page entry per the PDF spec, so we add a
    minimal one to keep these RIPs happy.
    """
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append(reader)
    for page in writer.pages:
        if "/Resources" not in page:
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/ProcSet"): ArrayObject([NameObject("/PDF")])}
            )
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def render_qr_pdf(url: str, size_mm: float) -> bytes:
    """Render a single QR as PDF bytes at the exact physical size."""
    qr = segno.make(url, error=ERROR_LEVEL)
    scale = scale_for_size(qr, size_mm)
    buffer = io.BytesIO()
    qr.save(buffer, kind="pdf", scale=scale, border=QUIET_ZONE_MODULES)
    return _add_page_resources(buffer.getvalue())


def generate(csv_path: str, size_mm: float, output_dir: str) -> int:
    """Generate one PDF per row. Returns the number of PDFs written."""
    written = 0
    for row_number, copies, url in read_rows(csv_path):
        subdir = os.path.join(output_dir, f"copie_{copies}")
        os.makedirs(subdir, exist_ok=True)
        out_path = os.path.join(subdir, f"qr_{row_number:04d}.pdf")

        with open(out_path, "wb") as handle:
            handle.write(render_qr_pdf(url, size_mm))
        written += 1
    return written


def generate_merged(csv_path: str, size_mm: float, output_dir: str) -> int:
    """Generate one multi-page PDF per copy count, one QR per page.

    Returns the number of merged PDFs written.
    """
    # Group rows by copy count so each count becomes its own PDF.
    groups: "dict[int, list[tuple[int, str]]]" = defaultdict(list)
    for row_number, copies, url in read_rows(csv_path):
        groups[copies].append((row_number, url))

    os.makedirs(output_dir, exist_ok=True)
    written = 0
    for copies in sorted(groups):
        writer = PdfWriter()
        for _row_number, url in groups[copies]:
            reader = PdfReader(io.BytesIO(render_qr_pdf(url, size_mm)))
            writer.append(reader)

        out_path = os.path.join(output_dir, f"copie_{copies}.pdf")
        with open(out_path, "wb") as handle:
            writer.write(handle)
        print(f"  copie_{copies}.pdf: {len(groups[copies])} page(s)")
        written += 1
    return written


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate individual print-ready QR code PDFs from a CSV file."
    )
    parser.add_argument(
        "csv",
        nargs="?",
        help="Path to the CSV file. If omitted, you'll be asked to pick one "
        "from the current directory.",
    )
    parser.add_argument(
        "-s",
        "--size",
        type=float,
        default=None,
        help="Final QR size in mm (quiet zone included). If omitted, you'll be "
        f"prompted (default {DEFAULT_SIZE_MM:g}).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default '{DEFAULT_OUTPUT_DIR}').",
    )
    parser.add_argument(
        "-m",
        "--merge",
        action="store_true",
        help="Instead of individual files, produce one multi-page PDF per copy "
        "count (one QR per page), named e.g. 'copie_1.pdf'.",
    )
    return parser.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)

    csv_path = args.csv if args.csv else choose_csv(os.getcwd())
    if not os.path.isfile(csv_path):
        sys.exit(f"CSV file not found: {csv_path}")

    size_mm = args.size if args.size is not None else ask_size_mm()
    if size_mm <= 0:
        sys.exit("Size must be greater than 0.")

    print(f"Reading {csv_path}, generating QR codes at {size_mm:g} mm...")
    if args.merge:
        count = generate_merged(csv_path, size_mm, args.output)
        print(
            f"Done. Wrote {count} merged PDF(s) under '{args.output}/', "
            "one per copy count."
        )
    else:
        count = generate(csv_path, size_mm, args.output)
        print(
            f"Done. Wrote {count} PDF(s) under '{args.output}/', "
            "grouped by copy count."
        )


if __name__ == "__main__":
    main()
