"""Deterministic synthetic 16-invoice golden dataset generator."""

from dataclasses import dataclass
import io
import json
from pathlib import Path
import random
from typing import Any

from PIL import Image, ImageDraw, ImageFilter
import pymupdf
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


@dataclass(frozen=True)
class InvoiceSpec:
    case_id: str
    filename: str
    tags: list[str]
    expected_status: str
    vendor_name: str
    vendor_address: str
    bill_to: str
    invoice_number: str | None
    invoice_date: str
    due_date: str | None
    currency: str
    line_items: list[dict[str, Any]]
    subtotal: float
    tax: float | None
    total: float
    tax_rate: float | None = None
    multipage: bool = False
    scan_mode: str | None = None  # "png" | "jpg" | None
    tilt_deg: float = 0.0
    obscure_invoice_number: bool = False


def _specs() -> list[InvoiceSpec]:
    return [
        InvoiceSpec(
            case_id="inv_01_services",
            filename="inv_01_services.pdf",
            tags=["clean", "pdf", "single_page"],
            expected_status="auto_approved",
            vendor_name="Harborline Cloud Partners",
            vendor_address="410 Market St, Suite 300, Austin, TX 78701",
            bill_to="Crestview Retail Group",
            invoice_number="INV-2026-101",
            invoice_date="2026-10-03",
            due_date="2026-11-02",
            currency="USD",
            line_items=[
                {"description": "Managed Kubernetes Cluster", "quantity": 1, "unit_price": 1200.00, "amount": 1200.00},
                {"description": "Observability Log Retention", "quantity": 4, "unit_price": 85.00, "amount": 340.00},
            ],
            subtotal=1540.00,
            tax=127.05,
            total=1667.05,
        ),
        InvoiceSpec(
            case_id="inv_02_hardware",
            filename="inv_02_hardware.pdf",
            tags=["clean", "pdf", "single_page"],
            expected_status="auto_approved",
            vendor_name="Redwood Workstation Supply",
            vendor_address="880 Industrial Pkwy, San Jose, CA 95112",
            bill_to="Atlas Design Studio",
            invoice_number="RW-88412",
            invoice_date="2026-10-11",
            due_date="2026-11-10",
            currency="USD",
            line_items=[
                {"description": "27-inch 4K Reference Monitor", "quantity": 3, "unit_price": 450.00, "amount": 1350.00},
                {"description": "Thunderbolt Dock Pro", "quantity": 3, "unit_price": 180.00, "amount": 540.00},
                {"description": "Braided DisplayPort Cable", "quantity": 6, "unit_price": 18.50, "amount": 111.00},
            ],
            subtotal=2001.00,
            tax=170.09,
            total=2171.09,
        ),
        InvoiceSpec(
            case_id="inv_03_saas",
            filename="inv_03_saas.pdf",
            tags=["clean", "pdf", "single_page"],
            expected_status="auto_approved",
            vendor_name="MetricFlow Analytics Inc.",
            vendor_address="200 Congress Ave, Boston, MA 02110",
            bill_to="Bayside Freight",
            invoice_number="MF-4092",
            invoice_date="2026-10-15",
            due_date="2026-11-14",
            currency="USD",
            line_items=[
                {"description": "Team BI Seat License", "quantity": 12, "unit_price": 45.00, "amount": 540.00},
                {"description": "Warehouse Sync Add-on", "quantity": 1, "unit_price": 250.00, "amount": 250.00},
            ],
            subtotal=790.00,
            tax=49.38,
            total=839.38,
        ),
        InvoiceSpec(
            case_id="inv_04_logistics",
            filename="inv_04_logistics.pdf",
            tags=["clean", "pdf", "single_page"],
            expected_status="auto_approved",
            vendor_name="BlueRidge Carrier Co.",
            vendor_address="1950 Dockside Rd, Savannah, GA 31401",
            bill_to="Kingston Imports Ltd",
            invoice_number="BR-77105",
            invoice_date="2026-10-18",
            due_date="2026-11-17",
            currency="USD",
            line_items=[
                {"description": "Container Drayage Port to Depot", "quantity": 2, "unit_price": 420.00, "amount": 840.00},
                {"description": "Pallet Cross-Dock Handling", "quantity": 18, "unit_price": 12.50, "amount": 225.00},
                {"description": "Customs Manifest Filing", "quantity": 1, "unit_price": 95.00, "amount": 95.00},
            ],
            subtotal=1160.00,
            tax=81.20,
            total=1241.20,
        ),
        InvoiceSpec(
            case_id="inv_05_consulting",
            filename="inv_05_consulting.pdf",
            tags=["clean", "pdf", "single_page"],
            expected_status="auto_approved",
            vendor_name="Keystone Data Advisory",
            vendor_address="550 Peachtree St, Atlanta, GA 30308",
            bill_to="Beacon Health Systems",
            invoice_number="KDA-2026-09",
            invoice_date="2026-10-20",
            due_date="2026-11-19",
            currency="USD",
            line_items=[
                {"description": "ETL Pipeline Architecture Hours", "quantity": 16, "unit_price": 165.00, "amount": 2640.00},
                {"description": "Data Quality Workshop", "quantity": 4, "unit_price": 190.00, "amount": 760.00},
            ],
            subtotal=3400.00,
            tax=0.00,
            total=3400.00,
        ),
        InvoiceSpec(
            case_id="inv_06_utilities",
            filename="inv_06_utilities.pdf",
            tags=["clean", "pdf", "single_page"],
            expected_status="auto_approved",
            vendor_name="Metro Fiber Broadband",
            vendor_address="75 Telecom Way, Denver, CO 80202",
            bill_to="Summit Labs",
            invoice_number="MFB-99031",
            invoice_date="2026-10-25",
            due_date="2026-11-25",
            currency="USD",
            line_items=[
                {"description": "10G Dedicated Fiber Circuit", "quantity": 1, "unit_price": 699.00, "amount": 699.00},
                {"description": "Static IPv4 Block /28", "quantity": 1, "unit_price": 45.00, "amount": 45.00},
            ],
            subtotal=744.00,
            tax=59.52,
            total=803.52,
        ),
        InvoiceSpec(
            case_id="inv_07_multipage_it",
            filename="inv_07_multipage_it.pdf",
            tags=["clean", "pdf", "multi_page"],
            expected_status="auto_approved",
            vendor_name="Vertex Infrastructure Group",
            vendor_address="900 Pine St, Seattle, WA 98101",
            bill_to="Cascade Financial",
            invoice_number="VIG-2026-304",
            invoice_date="2026-10-28",
            due_date="2026-11-27",
            currency="USD",
            line_items=[
                {"description": "Firewall Appliance Renewal", "quantity": 2, "unit_price": 520.00, "amount": 1040.00},
                {"description": "Endpoint EDR Seats", "quantity": 40, "unit_price": 9.00, "amount": 360.00},
                {"description": "SOC Triage Coverage", "quantity": 1, "unit_price": 800.00, "amount": 800.00},
                {"description": "Quarterly Pen Test Retainer", "quantity": 1, "unit_price": 1250.00, "amount": 1250.00},
                {"description": "Encrypted Offsite Backup 5TB", "quantity": 5, "unit_price": 32.00, "amount": 160.00},
                {"description": "On-call Incident Readiness", "quantity": 2, "unit_price": 175.00, "amount": 350.00},
            ],
            subtotal=3960.00,
            tax=356.40,
            total=4316.40,
            multipage=True,
        ),
        InvoiceSpec(
            case_id="inv_08_multipage_build",
            filename="inv_08_multipage_build.pdf",
            tags=["clean", "pdf", "multi_page"],
            expected_status="auto_approved",
            vendor_name="ironwood Fabrication Ltd.",
            vendor_address="340 Foundry Ave, Pittsburgh, PA 15201",
            bill_to="Riverfront Logistics",
            invoice_number="IFL-5108",
            invoice_date="2026-11-01",
            due_date="2026-12-01",
            currency="USD",
            line_items=[
                {"description": "Steel Racking Upright Frame", "quantity": 8, "unit_price": 145.00, "amount": 1160.00},
                {"description": "Cross Beam 96-inch", "quantity": 24, "unit_price": 38.00, "amount": 912.00},
                {"description": "Wire Decking Insert", "quantity": 24, "unit_price": 22.00, "amount": 528.00},
                {"description": "Anchor Bolt Kit", "quantity": 16, "unit_price": 7.50, "amount": 120.00},
                {"description": "Floor Safety Striping", "quantity": 1, "unit_price": 310.00, "amount": 310.00},
                {"description": "Installation Crew Labor", "quantity": 10, "unit_price": 95.00, "amount": 950.00},
            ],
            subtotal=3980.00,
            tax=278.60,
            total=4258.60,
            multipage=True,
        ),
        InvoiceSpec(
            case_id="inv_09_scan_office",
            filename="inv_09_scan_office.png",
            tags=["scan", "png", "noisy"],
            expected_status="auto_approved",
            vendor_name="Oakleaf Office Depot",
            vendor_address="112 Main St, Raleigh, NC 27601",
            bill_to="Piedmont Clinics",
            invoice_number="OOD-3319",
            invoice_date="2026-11-02",
            due_date="2026-12-02",
            currency="USD",
            line_items=[
                {"description": "Laser Toner Cartridge Black", "quantity": 4, "unit_price": 79.00, "amount": 316.00},
                {"description": "Copy Paper Case 10-Ream", "quantity": 6, "unit_price": 44.00, "amount": 264.00},
            ],
            subtotal=580.00,
            tax=42.05,
            total=622.05,
            scan_mode="png",
            tilt_deg=1.4,
        ),
        InvoiceSpec(
            case_id="inv_10_scan_catering",
            filename="inv_10_scan_catering.jpg",
            tags=["scan", "jpg", "noisy"],
            expected_status="auto_approved",
            vendor_name="Cedar Table Catering",
            vendor_address="64 Orchard Ln, Nashville, TN 37203",
            bill_to="Midtown Tech Summit",
            invoice_number="CTC-6120",
            invoice_date="2026-11-04",
            due_date="2026-11-18",
            currency="USD",
            line_items=[
                {"description": "Executive Lunch Box", "quantity": 25, "unit_price": 18.00, "amount": 450.00},
                {"description": "Cold Brew Coffee Carafe", "quantity": 5, "unit_price": 24.00, "amount": 120.00},
            ],
            subtotal=570.00,
            tax=52.73,
            total=622.73,
            scan_mode="jpg",
            tilt_deg=-1.8,
        ),
        InvoiceSpec(
            case_id="inv_11_scan_design",
            filename="inv_11_scan_design.png",
            tags=["scan", "png", "noisy"],
            expected_status="auto_approved",
            vendor_name="Brightline Print House",
            vendor_address="420 Elm St, Portland, OR 97204",
            bill_to="Pacific Roasters",
            invoice_number="BPH-904",
            invoice_date="2026-11-06",
            due_date="2026-12-06",
            currency="USD",
            line_items=[
                {"description": "Embossed Product Sleeve 1000x", "quantity": 2, "unit_price": 240.00, "amount": 480.00},
                {"description": "Die-Cut Shipping Sticker Roll", "quantity": 4, "unit_price": 35.00, "amount": 140.00},
            ],
            subtotal=620.00,
            tax=0.00,
            total=620.00,
            scan_mode="png",
            tilt_deg=2.1,
        ),
        InvoiceSpec(
            case_id="inv_12_zero_tax",
            filename="inv_12_zero_tax.pdf",
            tags=["clean", "pdf", "zero_tax"],
            expected_status="auto_approved",
            vendor_name="Clearwater Legal LLP",
            vendor_address="15 State St, Chicago, IL 60602",
            bill_to="Horizon Robotics",
            invoice_number="CL-2026-55",
            invoice_date="2026-11-08",
            due_date="2026-12-08",
            currency="USD",
            line_items=[
                {"description": "Trademark Renewal Filing", "quantity": 2, "unit_price": 475.00, "amount": 950.00},
                {"description": "MSA Redline Review", "quantity": 3, "unit_price": 300.00, "amount": 900.00},
            ],
            subtotal=1850.00,
            tax=0.00,
            total=1850.00,
        ),
        InvoiceSpec(
            case_id="inv_13_eur_invoice",
            filename="inv_13_eur_invoice.pdf",
            tags=["clean", "pdf", "non_usd"],
            expected_status="auto_approved",
            vendor_name="Nordic Sensor GmbH",
            vendor_address="Friedrichstr. 95, 10117 Berlin",
            bill_to="Alpen Cold Chain",
            invoice_number="NS-2026-812",
            invoice_date="2026-11-10",
            due_date="2026-12-10",
            currency="EUR",
            line_items=[
                {"description": "BLE Temperature Logger", "quantity": 10, "unit_price": 62.00, "amount": 620.00},
                {"description": "Calibration Certificate", "quantity": 10, "unit_price": 12.00, "amount": 120.00},
            ],
            subtotal=740.00,
            tax=140.60,
            total=880.60,
        ),
        InvoiceSpec(
            case_id="inv_14_no_due_date",
            filename="inv_14_no_due_date.pdf",
            tags=["clean", "pdf", "missing_optional"],
            expected_status="auto_approved",
            vendor_name="QuickShip Courier Services",
            vendor_address="288 Airport Blvd, Dallas, TX 75261",
            bill_to="LoneStar Auto Parts",
            invoice_number="QSC-4402",
            invoice_date="2026-11-12",
            due_date=None,
            currency="USD",
            line_items=[
                {"description": "Same-Day Regional Courier", "quantity": 3, "unit_price": 65.00, "amount": 195.00},
                {"description": "Fuel Surcharge", "quantity": 1, "unit_price": 15.00, "amount": 15.00},
            ],
            subtotal=210.00,
            tax=17.33,
            total=227.33,
        ),
        InvoiceSpec(
            case_id="inv_15_math_mismatch",
            filename="inv_15_math_mismatch.pdf",
            tags=["failure_case", "pdf", "math_mismatch"],
            expected_status="needs_review",
            vendor_name="Silverline Maintenance Co.",
            vendor_address="714 Oak St, Columbus, OH 43215",
            bill_to="Midwest Warehousing",
            invoice_number="SMC-1904",
            invoice_date="2026-11-14",
            due_date="2026-12-14",
            currency="USD",
            line_items=[
                {"description": "HVAC Filter Replacement", "quantity": 4, "unit_price": 55.00, "amount": 220.00},
                {"description": "Dock Door Motor Tune-up", "quantity": 2, "unit_price": 140.00, "amount": 280.00},
            ],
            subtotal=500.00,
            tax=35.00,
            total=580.00,  # Intentional +45.00 mismatch vs 535.00
        ),
        InvoiceSpec(
            case_id="inv_16_obscured_scan",
            filename="inv_16_obscured_scan.png",
            tags=["failure_case", "scan", "obscured_field"],
            expected_status="needs_review",
            vendor_name="Driftwood Marine Supply",
            vendor_address="19 Pier Rd, Tampa, FL 33602",
            bill_to="Gulf Charter Fleet",
            invoice_number=None,
            invoice_date="2026-11-16",
            due_date="2026-12-16",
            currency="USD",
            line_items=[
                {"description": "Marine Bilge Pump 12V", "quantity": 2, "unit_price": 115.00, "amount": 230.00},
                {"description": "Braided Dock Line 50ft", "quantity": 4, "unit_price": 28.00, "amount": 112.00},
            ],
            subtotal=342.00,
            tax=23.94,
            total=365.94,
            scan_mode="png",
            tilt_deg=-1.5,
            obscure_invoice_number=True,
        ),
        InvoiceSpec(
            case_id="inv_17_tax_rate_only",
            filename="inv_17_tax_rate_only.pdf",
            tags=["clean", "pdf", "tax_rate_only"],
            expected_status="auto_approved",
            vendor_name="Zylker Thread & Weave",
            vendor_address="14B Northern St, New York, NY 10001",
            bill_to="Melba R. Scott",
            invoice_number="INV-000002",
            invoice_date="2023-05-18",
            due_date="2023-05-18",
            currency="USD",
            line_items=[
                {"description": "Pepe Jeans", "quantity": 1, "unit_price": 24.99, "amount": 24.99},
                {"description": "Boys Shirt", "quantity": 1, "unit_price": 16.99, "amount": 16.99},
                {"description": "Men Shirt", "quantity": 1, "unit_price": 19.99, "amount": 19.99},
            ],
            subtotal=61.97,
            tax=None,
            tax_rate=5.0,
            total=65.06,
        ),
    ]


def _currency_symbol(code: str) -> str:
    return {"USD": "$", "EUR": "EUR ", "GBP": "GBP "}.get(code, f"{code} ")


def _render_pdf_bytes(spec: InvoiceSpec) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    sym = _currency_symbol(spec.currency)

    def draw_header(page_label: str) -> float:
        c.setFont("Helvetica-Bold", 18)
        c.drawString(54, height - 58, spec.vendor_name)
        c.setFont("Helvetica", 10)
        c.drawString(54, height - 76, spec.vendor_address)

        c.setFont("Helvetica-Bold", 20)
        c.drawRightString(width - 54, height - 58, "INVOICE")
        c.setFont("Helvetica", 10)
        inv_text = spec.invoice_number if spec.invoice_number else "DMS-99812"
        c.drawRightString(width - 54, height - 78, f"Invoice No: {inv_text}")
        c.drawRightString(width - 54, height - 93, f"Invoice Date: {spec.invoice_date}")
        if spec.due_date:
            c.drawRightString(width - 54, height - 108, f"Due Date: {spec.due_date}")
        c.drawRightString(width - 54, height - 123, f"Currency: {spec.currency}")

        c.setFont("Helvetica-Bold", 10)
        c.drawString(54, height - 118, "BILL TO:")
        c.setFont("Helvetica", 10)
        c.drawString(54, height - 133, spec.bill_to)
        c.setFont("Helvetica", 9)
        c.drawRightString(width - 54, 32, page_label)
        return height - 170

    def draw_table_header(y: float) -> float:
        c.setFillColorRGB(0.93, 0.95, 0.97)
        c.rect(54, y - 16, width - 108, 22, fill=1, stroke=0)
        c.setFillColorRGB(0.1, 0.1, 0.1)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(62, y - 10, "Description")
        c.drawRightString(375, y - 10, "Qty")
        c.drawRightString(460, y - 10, "Unit Price")
        c.drawRightString(width - 62, y - 10, "Amount")
        return y - 34

    if spec.multipage:
        split = 3
        chunks = [spec.line_items[:split], spec.line_items[split:]]
    else:
        chunks = [spec.line_items]

    total_pages = len(chunks)
    for page_idx, items in enumerate(chunks, start=1):
        y = draw_header(f"Page {page_idx} of {total_pages}")
        y = draw_table_header(y)
        c.setFont("Helvetica", 10)
        for item in items:
            c.drawString(62, y, item["description"])
            c.drawRightString(375, y, str(item["quantity"]))
            c.drawRightString(460, y, f"{sym}{item['unit_price']:,.2f}")
            c.drawRightString(width - 62, y, f"{sym}{item['amount']:,.2f}")
            c.setStrokeColorRGB(0.85, 0.87, 0.90)
            c.line(54, y - 6, width - 54, y - 6)
            y -= 24

        if page_idx == total_pages:
            y -= 16
            c.setFont("Helvetica", 10)
            c.drawRightString(460, y, "Subtotal:")
            c.drawRightString(width - 62, y, f"{sym}{spec.subtotal:,.2f}")
            y -= 18
            if spec.tax is not None:
                c.drawRightString(460, y, "Tax:")
                c.drawRightString(width - 62, y, f"{sym}{spec.tax:,.2f}")
            elif spec.tax_rate is not None:
                c.drawRightString(460, y, "Tax Rate:")
                c.drawRightString(width - 62, y, f"{spec.tax_rate:.2f}%")
            y -= 22
            c.setFont("Helvetica-Bold", 12)
            c.drawRightString(460, y, "Total:")
            c.drawRightString(width - 62, y, f"{sym}{spec.total:,.2f}")

        c.showPage()

    c.save()
    return buf.getvalue()


def _pdf_to_scan_image(
    pdf_bytes: bytes, *, fmt: str, tilt_deg: float, obscure_number: bool, rng: random.Random
) -> bytes:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        pix = doc.load_page(0).get_pixmap(matrix=pymupdf.Matrix(150 / 72.0, 150 / 72.0), alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    finally:
        doc.close()

    if obscure_number:
        draw = ImageDraw.Draw(img)
        # Cover the printed Invoice No area in the top-right header with a solid smudge
        w, h = img.size
        draw.rectangle(
            [int(w * 0.64), int(h * 0.085), int(w * 0.94), int(h * 0.115)],
            fill=(28, 28, 30),
        )

    img = img.rotate(tilt_deg, expand=False, fillcolor=(248, 248, 246))

    # Add deterministic scanner speckles
    draw = ImageDraw.Draw(img)
    w, h = img.size
    for _ in range(180):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        shade = rng.randint(180, 230)
        draw.point((x, y), fill=(shade, shade, shade))

    if obscure_number:
        img = img.filter(ImageFilter.GaussianBlur(radius=0.6))

    out = io.BytesIO()
    if fmt == "jpg":
        img.save(out, format="JPEG", quality=82)
    else:
        img.save(out, format="PNG")
    return out.getvalue()


def generate_golden_dataset(output_dir: Path, seed: int = 42) -> Path:
    """Generate 16 deterministic synthetic invoices, labels, and manifest.json."""
    rng = random.Random(seed)
    files_dir = output_dir / "files"
    labels_dir = output_dir / "labels"
    files_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)

    manifest_cases: list[dict[str, Any]] = []
    for spec in _specs():
        pdf_bytes = _render_pdf_bytes(spec)
        if spec.scan_mode in ("png", "jpg"):
            file_bytes = _pdf_to_scan_image(
                pdf_bytes,
                fmt=spec.scan_mode,
                tilt_deg=spec.tilt_deg,
                obscure_number=spec.obscure_invoice_number,
                rng=rng,
            )
        else:
            file_bytes = pdf_bytes

        rel_file = f"files/{spec.filename}"
        rel_label = f"labels/{spec.case_id}.json"
        (output_dir / rel_file).write_bytes(file_bytes)

        label_payload = {
            "case_id": spec.case_id,
            "expected_status": spec.expected_status,
            "tags": spec.tags,
            "data": {
                "vendor_name": spec.vendor_name,
                "invoice_number": spec.invoice_number,
                "invoice_date": spec.invoice_date,
                "due_date": spec.due_date,
                "currency": spec.currency,
                "line_items": spec.line_items,
                "subtotal": spec.subtotal,
                "tax": spec.tax,
                "tax_rate": spec.tax_rate,
                "total": spec.total,
            },
        }
        (output_dir / rel_label).write_text(
            json.dumps(label_payload, indent=2), encoding="utf-8"
        )
        manifest_cases.append(
            {
                "case_id": spec.case_id,
                "file_path": rel_file,
                "label_path": rel_label,
                "expected_status": spec.expected_status,
                "tags": spec.tags,
            }
        )

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps({"suite_name": "invoice-golden-v1", "seed": seed, "cases": manifest_cases}, indent=2),
        encoding="utf-8",
    )
    return manifest_path


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    out = generate_golden_dataset(here, seed=42)
    print(f"Generated golden dataset manifest at {out}")
