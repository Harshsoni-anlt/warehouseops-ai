# SPDX-License-Identifier: Apache-2.0
"""Write a synthetic one-page invoice PDF with a real text layer.

Standard library only, and the same bytes on every run. The supplier, buyer and
figures are made up, and the page says so. Run from the repo root:

    python scripts/tools/make_synthetic_invoice.py
"""

from pathlib import Path

OUT = (
    Path(__file__).resolve().parents[2]
    / "data/sample/test_documents/SYNTHETIC_invoice_text_layer.pdf"
)

LINES = [
    "SYNTHETIC SAMPLE - NOT A REAL INVOICE",
    "INVOICE INV-0001",
    "Supplier: Nowhere Pallet Supplies, a fictional company",
    "Bill to: Demo Warehouse, fictional",
    "Invoice date: 2026-01-15",
    "Stretch wrap roll x 10    1200.00",
    "Wooden pallet x 20    3000.00",
    "Total due: 4200.00",
]


def pdf_bytes(lines=LINES) -> bytes:
    """One page, Helvetica, one text line per entry. Text must not contain ( ) or \\."""
    ops = [b"BT /F1 12 Tf 72 720 Td 16 TL"]
    ops += [b"(%s) '" % line.encode("ascii") for line in lines]
    ops.append(b"ET")
    stream = b"\n".join(ops)
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


if __name__ == "__main__":
    OUT.write_bytes(pdf_bytes())
    print(f"wrote {OUT.name} ({OUT.stat().st_size} bytes)")
