from pathlib import Path
from PIL import Image, ImageDraw


def pdf_bytes(title: str, invoice: str, amount: str) -> bytes:
    text = f"BT /F1 18 Tf 72 700 Td ({title}) Tj 0 -32 Td /F1 12 Tf ({invoice}) Tj 0 -20 Td ({amount}) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(text)).encode() + b" >>\nstream\n" + text.encode() + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode())
        data.extend(obj)
        data.extend(b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(objects)+1}\n".encode())
    data.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(
        f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(data)


def seed() -> None:
    home = Path.home()
    desktop = home / "Desktop"
    downloads = home / "Downloads"
    desktop.mkdir(parents=True, exist_ok=True)
    downloads.mkdir(parents=True, exist_ok=True)

    marker = home / ".fixtures_seeded"
    if marker.exists():
        return

    for name, invoice, amount in [
        ("invoice_acme", "INVOICE-ACME-001", "$1,240.00"),
        ("invoice_nova", "INVOICE-NOVA-002", "$875.50"),
        ("invoice_orbit", "INVOICE-ORBIT-003", "$3,410.25"),
    ]:
        (downloads / f"{name}.pdf").write_bytes(pdf_bytes("Invoice", invoice, amount))

    for i, color in enumerate(("red", "green", "blue"), 1):
        image = Image.new("RGB", (320, 180), color=color)
        draw = ImageDraw.Draw(image)
        draw.text((20, 20), f"Fixture screenshot {i}", fill="white")
        image.save(desktop / f"fixture_{i}.png")

    marker.write_text("seeded\n", encoding="utf-8")


if __name__ == "__main__":
    seed()
