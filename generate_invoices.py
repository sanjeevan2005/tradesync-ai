"""Generate sample invoice PDFs using PyMuPDF (fitz).

Usage:
    python generate_invoices.py              # Generate all 3 default invoices

Modify the draw functions or add new ones to create custom test invoices.
"""
import fitz
import os

OUTPUT_DIR = "data/sample_invoices"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def create_pdf(filename, draw_func):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    draw_func(page)
    doc.save(os.path.join(OUTPUT_DIR, filename))
    doc.close()
    print(f"Created {filename}")


def draw_invoice_valid(page):
    """Complete, correct invoice — slightly messy SME formatting."""
    # Letterhead area - colored header block
    header_rect = fitz.Rect(0, 0, 595, 90)
    page.draw_rect(header_rect, color=(0.15, 0.22, 0.38), fill=(0.15, 0.22, 0.38))

    page.insert_text((40, 35), "RAJESH TEXTILES PVT LTD",
                      fontsize=18, fontname="helv", color=(1, 1, 1))
    page.insert_text((40, 55), "No. 14, Thiruvalluvar Street, T. Nagar, Chennai 600017, Tamil Nadu, INDIA",
                      fontsize=8, fontname="helv", color=(0.8, 0.8, 0.9))
    page.insert_text((40, 68), "Ph: +91 44 2834 0091  |  Email: exports@rajeshtextiles.in  |  GSTIN: 33AABCR1234F1Z5",
                      fontsize=7, fontname="helv", color=(0.8, 0.8, 0.9))

    # Invoice title - off center intentionally
    page.insert_text((210, 120), "COMMERCIAL INVOICE",
                      fontsize=14, fontname="helv", color=(0.1, 0.1, 0.1))

    # Invoice details - slightly inconsistent spacing
    y = 150
    details = [
        ("Invoice No:", "RT/EXP/2025-26/0347"),
        ("Date:", "March 27, 2025"),
        ("Payment Terms:", "Net 30 days from B/L date"),
        ("Shipment Mode:", "Sea Freight (FCL)"),
    ]
    for label, value in details:
        page.insert_text((40, y), label, fontsize=9, fontname="helv", color=(0.3, 0.3, 0.3))
        page.insert_text((160, y), value, fontsize=9, fontname="helv", color=(0, 0, 0))
        y += 16

    # Buyer info
    y += 10
    page.insert_text((40, y), "BUYER / CONSIGNEE:", fontsize=9, fontname="helv", color=(0.3, 0.3, 0.3))
    y += 15
    buyer_lines = [
        "Al Fahim Trading LLC",
        "Warehouse 7, Al Quoz Industrial Area 3",
        "P.O. Box 28451, Dubai, UAE",
        "Tel: +971 4 338 7620  |  Email: imports@alfahim.ae",
    ]
    for line in buyer_lines:
        page.insert_text((40, y), line, fontsize=9, fontname="helv")
        y += 13

    # Horizontal line
    y += 8
    page.draw_line((40, y), (555, y), color=(0.7, 0.7, 0.7), width=0.5)
    y += 5

    # Table header
    y += 15
    headers = ["S.No", "Description of Goods", "HS Code", "Qty", "Unit", "Rate (USD)", "Amount (USD)"]
    x_positions = [40, 70, 270, 340, 375, 420, 500]
    for i, h in enumerate(headers):
        page.insert_text((x_positions[i], y), h, fontsize=8, fontname="helv", color=(0.2, 0.2, 0.2))

    page.draw_line((40, y + 4), (555, y + 4), color=(0.5, 0.5, 0.5), width=0.5)
    y += 20

    # Single cargo line
    page.insert_text((45, y), "1", fontsize=9, fontname="helv")
    page.insert_text((70, y), "Cotton Woven Fabric", fontsize=9, fontname="helv")
    page.insert_text((70, y + 12), "(Unbleached, >85% cotton, weight >200 g/m2)", fontsize=7, fontname="helv", color=(0.4, 0.4, 0.4))
    page.insert_text((270, y), "520942", fontsize=9, fontname="helv")
    page.insert_text((340, y), "500", fontsize=9, fontname="helv")
    page.insert_text((375, y), "Bales", fontsize=9, fontname="helv")
    page.insert_text((425, y), "90.00", fontsize=9, fontname="helv")
    page.insert_text((500, y), "45,000.00", fontsize=9, fontname="helv")

    y += 35
    page.draw_line((40, y), (555, y), color=(0.7, 0.7, 0.7), width=0.5)

    # Totals
    y += 18
    page.insert_text((400, y), "TOTAL FOB:", fontsize=10, fontname="helv", color=(0.2, 0.2, 0.2))
    page.insert_text((490, y), "USD 45,000.00", fontsize=10, fontname="helv")

    # Shipping details section
    y += 40
    page.draw_line((40, y), (555, y), color=(0.7, 0.7, 0.7), width=0.5)
    y += 18
    page.insert_text((40, y), "SHIPPING DETAILS", fontsize=10, fontname="helv", color=(0.15, 0.22, 0.38))

    y += 20
    shipping = [
        ("Port of Loading:", "Chennai Port (INMAA)"),
        ("Port of Discharge:", "Jebel Ali, Dubai (AEJEA)"),
        ("Container:", "1 x 20FT Standard Dry"),
        ("Gross Weight:", "12,500 kgs"),
        ("Net Weight:", "11,800 kgs"),
        ("No. of Packages:", "500 bales on 25 pallets"),
        ("Country of Origin:", "India"),
        ("Currency:", "USD"),
    ]
    for label, value in shipping:
        page.insert_text((40, y), label, fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
        page.insert_text((170, y), value, fontsize=9, fontname="helv")
        y += 15

    # Documents section
    y += 15
    page.insert_text((40, y), "DOCUMENTS ENCLOSED:", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    y += 14
    docs = [
        "1. Commercial Invoice (this document)",
        "2. Packing List (ref: PL/RT/0347)",
        "3. Bill of Lading (ref: MAEU-CHN-DBX-250327)",
        "4. Certificate of Origin — India (Chamber ref: COO/CHN/2025/8847)",
    ]
    for d in docs:
        page.insert_text((50, y), d, fontsize=8, fontname="helv")
        y += 12

    # Footer - messy stamp area
    y += 25
    page.draw_line((40, y), (555, y), color=(0.7, 0.7, 0.7), width=0.5)
    y += 15
    page.insert_text((40, y), "For RAJESH TEXTILES PVT LTD", fontsize=9, fontname="helv")
    y += 25
    page.insert_text((40, y), "______________________", fontsize=9, fontname="helv", color=(0.5, 0.5, 0.5))
    y += 12
    page.insert_text((40, y), "Authorised Signatory", fontsize=7, fontname="helv", color=(0.5, 0.5, 0.5))

    # Stamp-like circle
    center = fitz.Point(480, y - 15)
    page.draw_circle(center, 30, color=(0.7, 0.1, 0.1), width=1.5)
    page.insert_text((458, y - 20), "RAJESH", fontsize=7, fontname="helv", color=(0.7, 0.1, 0.1))
    page.insert_text((453, y - 10), "TEXTILES", fontsize=7, fontname="helv", color=(0.7, 0.1, 0.1))


def draw_invoice_missing_hs(page):
    """Incomplete, hastily typed invoice — missing HS code, net weight, vague value."""
    # Simple header - no fancy letterhead, just typed
    page.insert_text((40, 40), "PUNJAB AGRI EXPORTS", fontsize=16, fontname="helv")
    page.insert_text((40, 58), "21-B, Gulberg III, Main Boulevard, Lahore, Pakistan",
                      fontsize=9, fontname="helv", color=(0.3, 0.3, 0.3))
    page.insert_text((40, 72), "Cell: +92 321 456 7890", fontsize=9, fontname="helv", color=(0.3, 0.3, 0.3))

    # Handwritten-style "INVOICE" - off to the right
    page.insert_text((430, 40), "INVOICE", fontsize=14, fontname="helv", color=(0, 0, 0))

    y = 100
    page.draw_line((40, y), (555, y), color=(0, 0, 0), width=0.8)

    y += 20
    # Informal details - inconsistent formatting
    info_lines = [
        "Invoice #:   PAE-2025-188",
        "Date:        25/03/2025",
        "",
        "To:          Gulf Fresh Foods",
        "             Sharjah, UAE",
        "             Industrial Area 6",
        "             Contact: Mr. Ahmed  (+971 6 543 2100)",
    ]
    for line in info_lines:
        if line:
            page.insert_text((40, y), line, fontsize=9, fontname="helv")
        y += 14

    y += 10
    page.insert_text((40, y), "Dear Sir,", fontsize=9, fontname="helv")
    y += 16
    page.insert_text((40, y), "Please find below details of shipment as discussed over phone:", fontsize=9, fontname="helv")

    y += 25
    page.draw_line((40, y), (555, y), color=(0.5, 0.5, 0.5), width=0.5)
    y += 5

    # Messy table - no proper columns
    headers_text = "Item                                              Qty              Amount"
    page.insert_text((40, y + 12), headers_text, fontsize=8, fontname="helv", color=(0.3, 0.3, 0.3))
    y += 18
    page.draw_line((40, y), (555, y), color=(0.5, 0.5, 0.5), width=0.5)
    y += 15

    # The cargo line - no HS code, vague description
    page.insert_text((40, y), "1.  Basmati Rice - Premium Grade", fontsize=10, fontname="helv")
    y += 14
    page.insert_text((55, y), "(Long grain, aged 2 years, 1121 variety)", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    page.insert_text((330, y), "600 bags", fontsize=9, fontname="helv")
    page.insert_text((440, y), "approx $32K", fontsize=9, fontname="helv")

    y += 30
    page.draw_line((40, y), (555, y), color=(0.5, 0.5, 0.5), width=0.5)

    # Shipping info - incomplete
    y += 20
    page.insert_text((40, y), "Shipping Info:", fontsize=9, fontname="helv", color=(0, 0, 0))
    y += 18

    shipping = [
        "- Container: 40ft standard",
        "- Gross wt: 18,000 kg (approx)",
        "- Loading from: Karachi port",
        "- Destination: Jebel Ali",
        "- Packaging: 50kg PP bags on wooden pallets",
    ]
    for s in shipping:
        page.insert_text((50, y), s, fontsize=9, fontname="helv")
        y += 15

    # Note at bottom - informal
    y += 20
    page.insert_text((40, y), "Note: packing list will be sent separately. B/L copy to follow once", fontsize=8, fontname="helv", color=(0.3, 0.3, 0.3))
    y += 12
    page.insert_text((40, y), "vessel is confirmed. Please arrange LC at earliest.", fontsize=8, fontname="helv", color=(0.3, 0.3, 0.3))

    y += 30
    page.insert_text((40, y), "Regards,", fontsize=9, fontname="helv")
    y += 16
    page.insert_text((40, y), "Tariq Mahmood", fontsize=9, fontname="helv")
    y += 13
    page.insert_text((40, y), "Punjab Agri Exports", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    y += 13
    page.insert_text((40, y), "tariq@punjabagri.pk  |  +92 321 456 7890", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))

    # Scribbled note at bottom right - like a handwritten addition
    y += 40
    page.insert_text((350, y), "** pls confirm HS code - will check **", fontsize=7, fontname="helv", color=(0.6, 0.1, 0.1))


def draw_invoice_overweight(page):
    """Clean invoice but with weight violation — 35,000 kg in a 20FT container."""
    # Professional header
    header_rect = fitz.Rect(0, 0, 595, 85)
    page.draw_rect(header_rect, color=(0.05, 0.05, 0.05), fill=(0.95, 0.95, 0.95))

    page.insert_text((40, 30), "STEELCRAFT INDUSTRIES", fontsize=16, fontname="helv", color=(0.1, 0.1, 0.1))
    page.insert_text((40, 48), "Plot C-12, MIDC Industrial Area, Andheri East, Mumbai 400093, India",
                      fontsize=8, fontname="helv", color=(0.3, 0.3, 0.3))
    page.insert_text((40, 62), "Tel: +91 22 2836 4500  |  Fax: +91 22 2836 4501  |  info@steelcraftindia.com",
                      fontsize=7, fontname="helv", color=(0.3, 0.3, 0.3))
    page.insert_text((40, 74), "CIN: U27310MH2015PTC123456  |  IEC: 0315067891  |  GSTIN: 27AABCS5678K1Z2",
                      fontsize=7, fontname="helv", color=(0.4, 0.4, 0.4))

    # Invoice title box
    title_rect = fitz.Rect(400, 95, 555, 125)
    page.draw_rect(title_rect, color=(0.1, 0.1, 0.1), fill=(0.1, 0.15, 0.3))
    page.insert_text((420, 115), "EXPORT INVOICE", fontsize=12, fontname="helv", color=(1, 1, 1))

    y = 140
    # Two column layout for invoice details
    left_details = [
        ("Invoice No:", "SCI/EXP/24-25/1092"),
        ("Date:", "28-Mar-2025"),
        ("IEC Code:", "0315067891"),
        ("Pre-Carriage By:", "Road"),
    ]
    right_details = [
        ("Buyer's Ref:", "PO-ECM-2025-0441"),
        ("Terms:", "CIF Abu Dhabi"),
        ("Insurance:", "Covered by buyer"),
        ("Currency:", "USD"),
    ]

    for i, ((ll, lv), (rl, rv)) in enumerate(zip(left_details, right_details)):
        page.insert_text((40, y), ll, fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
        page.insert_text((120, y), lv, fontsize=9, fontname="helv")
        page.insert_text((340, y), rl, fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
        page.insert_text((430, y), rv, fontsize=9, fontname="helv")
        y += 15

    y += 8
    page.draw_line((40, y), (555, y), color=(0.3, 0.3, 0.3), width=0.8)

    # Consignee box
    y += 12
    page.insert_text((40, y), "CONSIGNEE:", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    y += 14
    consignee = [
        "Emirates Construction Materials LLC",
        "Mussafah Industrial Area, Sector MW-4",
        "P.O. Box 9173, Abu Dhabi, UAE",
        "Tel: +971 2 550 8800",
    ]
    for c in consignee:
        page.insert_text((40, y), c, fontsize=9, fontname="helv")
        y += 13

    y += 8
    page.draw_line((40, y), (555, y), color=(0.3, 0.3, 0.3), width=0.8)

    # Cargo table
    y += 15
    col_headers = ["#", "Description", "HS Code", "Qty", "Unit", "Unit Price", "Total USD"]
    col_x = [40, 60, 250, 320, 365, 420, 500]

    # Header background
    header_bg = fitz.Rect(38, y - 10, 557, y + 4)
    page.draw_rect(header_bg, color=(0.1, 0.15, 0.3), fill=(0.1, 0.15, 0.3))
    for i, h in enumerate(col_headers):
        page.insert_text((col_x[i], y), h, fontsize=8, fontname="helv", color=(1, 1, 1))

    y += 18

    # Cargo row
    page.insert_text((43, y), "1", fontsize=9, fontname="helv")
    page.insert_text((60, y), "Steel Reinforcement Bars", fontsize=9, fontname="helv")
    y += 13
    page.insert_text((60, y), "(TMT Fe500D, 12mm dia, 12m length)", fontsize=7, fontname="helv", color=(0.4, 0.4, 0.4))
    page.insert_text((250, y - 13), "721420", fontsize=9, fontname="helv")
    page.insert_text((320, y - 13), "2,800", fontsize=9, fontname="helv")
    page.insert_text((365, y - 13), "Pcs", fontsize=9, fontname="helv")
    page.insert_text((420, y - 13), "10.00", fontsize=9, fontname="helv")
    page.insert_text((500, y - 13), "28,000.00", fontsize=9, fontname="helv")

    y += 15
    page.draw_line((40, y), (555, y), color=(0.7, 0.7, 0.7), width=0.5)

    # Totals
    y += 15
    page.insert_text((400, y), "Total FOB:", fontsize=9, fontname="helv", color=(0.3, 0.3, 0.3))
    page.insert_text((490, y), "USD 28,000.00", fontsize=10, fontname="helv")

    # Shipping details - this is where the violation is
    y += 30
    page.draw_line((40, y), (555, y), color=(0.3, 0.3, 0.3), width=0.8)
    y += 15
    page.insert_text((40, y), "SHIPMENT DETAILS", fontsize=10, fontname="helv", color=(0.1, 0.15, 0.3))
    y += 20

    shipping = [
        ("Port of Loading:", "Nhava Sheva (INNSA), Mumbai"),
        ("Port of Discharge:", "Khalifa Port, Abu Dhabi (AEKHL)"),
        ("Final Destination:", "Abu Dhabi, UAE"),
        ("Container Type:", "20FT Standard Dry"),
        ("Gross Weight:", "35,000 kgs"),
        ("Net Weight:", "34,200 kgs"),
        ("No. of Packages:", "70 bundles, steel strapped"),
        ("Country of Origin:", "India"),
        ("Marks & Numbers:", "ECM/ABD/2025 — Lot 441"),
    ]
    for label, value in shipping:
        page.insert_text((40, y), label, fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
        page.insert_text((180, y), value, fontsize=9, fontname="helv")
        y += 15

    # Documents
    y += 10
    page.insert_text((40, y), "Documents:", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    y += 14
    docs = [
        "Commercial Invoice (3 originals + 3 copies)",
        "Packing List",
        "Bill of Lading (to order, blank endorsed)",
        "Mill Test Certificate (EN 10204 Type 3.1)",
    ]
    for d in docs:
        page.insert_text((50, y), "- " + d, fontsize=8, fontname="helv")
        y += 12

    # Declaration
    y += 15
    page.insert_text((40, y), "We declare that this invoice shows the actual price of the goods described and",
                      fontsize=7, fontname="helv", color=(0.4, 0.4, 0.4))
    y += 10
    page.insert_text((40, y), "that all particulars are true and correct.",
                      fontsize=7, fontname="helv", color=(0.4, 0.4, 0.4))

    y += 25
    page.insert_text((40, y), "For STEELCRAFT INDUSTRIES", fontsize=9, fontname="helv")
    y += 25
    page.insert_text((40, y), "___________________________", fontsize=9, fontname="helv", color=(0.5, 0.5, 0.5))
    y += 12
    page.insert_text((40, y), "Vikram Patel — Director (Exports)", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))


if __name__ == "__main__":
    create_pdf("invoice_valid.pdf", draw_invoice_valid)
    create_pdf("invoice_missing_hs.pdf", draw_invoice_missing_hs)
    create_pdf("invoice_overweight.pdf", draw_invoice_overweight)
    print("\nAll 3 invoices generated.")
