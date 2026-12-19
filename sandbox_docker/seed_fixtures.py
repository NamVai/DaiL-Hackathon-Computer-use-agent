import csv
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

_TEAMS = [
    "Arsenal", "Chelsea", "Liverpool", "Man City", "Man United",
    "Tottenham", "Newcastle", "Aston Villa", "Brighton", "West Ham",
]
_REGIONS = ["North", "South", "East"]


def _match_rows():
    """Deterministic 40-match football dataset (Premier League + FA Cup, Aug-Oct 2024)."""
    rows = []
    n = len(_TEAMS)
    for week in range(8):
        matchday = date(2024, 8, 17) + timedelta(days=7 * week)
        for i in range(n // 2):
            home = _TEAMS[(i + week) % n]
            away = _TEAMS[(n - 1 - i + week) % n]
            if home == away:
                continue
            idx = len(rows)
            rows.append({
                "date": (matchday + timedelta(days=idx % 2)).isoformat(),
                "competition": "Premier League" if week < 6 else "FA Cup",
                "home_team": home,
                "away_team": away,
                "home_goals": (idx * 7 + 1) % 4,
                "away_goals": (idx * 5 + 2) % 3,
                "attendance": 20000 + (idx * 7919) % 50000,
            })
    return rows


def _sales_rows():
    """Deterministic 36-row sales dataset (12 months x 3 regions)."""
    rows = []
    for month in range(1, 13):
        for r_idx, region in enumerate(_REGIONS):
            orders = 120 + (month * 13 + r_idx * 7) % 80
            rows.append({
                "month": f"2024-{month:02d}",
                "region": region,
                "orders": orders,
                "revenue_usd": round(orders * (42.5 + r_idx * 6), 2),
            })
    return rows


DATA_README = """Sandbox datasets for analysis tasks
====================================
~/Documents/data/match_results.csv
  columns: date, competition, home_team, away_team, home_goals, away_goals, attendance
  40 football matches (Premier League + FA Cup), Aug-Oct 2024.

~/Documents/data/sales_2024.csv
  columns: month, region, orders, revenue_usd
  12 months x 3 regions (North, South, East).

Tips
  Use run_python_batch with the stdlib csv + statistics modules (pandas is NOT installed).
  Example questions: "Which team has the most wins?", "Average attendance by competition?",
  "Total revenue by region?"
"""


def _seed_datasets(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "match_results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "competition", "home_team", "away_team", "home_goals", "away_goals", "attendance"])
        writer.writeheader()
        writer.writerows(_match_rows())
    with (folder / "sales_2024.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["month", "region", "orders", "revenue_usd"])
        writer.writeheader()
        writer.writerows(_sales_rows())
    (folder / "README.txt").write_text(DATA_README, encoding="utf-8")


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

    # Analysis datasets live in ~/Documents/data (always refreshed on seed/reset).
    _seed_datasets(home / "Documents" / "data")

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
