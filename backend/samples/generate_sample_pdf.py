from pathlib import Path


PAGES = [
    [
        "FICTIONAL SAMPLE CASE RECORD - NOT A REAL CASE",
        "Page 1 - Vehicle repair dispute",
        "Applicant: Mira Sen. Respondent: Northstar Repair Workshop.",
        "The applicant says the vehicle was delivered for engine repair on 3 March 2025.",
        "The repair invoice is dated 10 March 2025.",
        "A written notice was served on 14 March 2025.",
        "Argument 1: The workshop did not replace the damaged oil pump listed in its estimate.",
        "Argument 2: The invoice charged for work that the applicant says was not completed.",
    ],
    [
        "FICTIONAL SAMPLE CASE RECORD - NOT A REAL CASE",
        "Page 2 - Remaining submissions",
        "Argument 3: The repair record notes continuing engine noise after the vehicle was returned.",
        "The applicant requests reimbursement of the repair charge and inspection costs.",
        "The workshop denies that the engine noise was caused by its repair work.",
        "This synthetic record contains no court ruling or binding legal principle.",
    ],
]


def _escape_pdf_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _page_stream(lines: list[str]) -> bytes:
    commands = ["BT", "/F1 11 Tf", "72 730 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.append("0 -22 Td")
        commands.append(f"({_escape_pdf_text(line)}) Tj")
    commands.append("ET")
    return "\n".join(commands).encode("ascii")


def create_pdf(destination: Path) -> None:
    streams = [_page_stream(page) for page in PAGES]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 7 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(streams[0])).encode("ascii") + b" >>\nstream\n"
        + streams[0]
        + b"\nendstream",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>",
        b"<< /Length " + str(len(streams[1])).encode("ascii") + b" >>\nstream\n"
        + streams[1]
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for object_id, object_body in enumerate(objects, start=1):
        offsets.append(len(content))
        content.extend(f"{object_id} 0 obj\n".encode("ascii"))
        content.extend(object_body)
        content.extend(b"\nendobj\n")

    xref_offset = len(content)
    content.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    content.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    content.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)


if __name__ == "__main__":
    create_pdf(Path(__file__).with_name("sample_legal_record.pdf"))
