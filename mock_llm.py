"""Deterministic fallback logic for zero-key demo mode.

These helpers let the TradeSync AI demo run without OpenAI or email
credentials. They are intentionally simple and keyed to the bundled sample
invoices plus a small set of common cargo descriptions.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Tuple

from models import Address, ComplianceResult, ExtractedShipmentData, LineItem


def _contains_any(text: str, phrases: Iterable[str]) -> bool:
    """Return True when any candidate phrase appears in the lowercase text."""
    return any(phrase in text for phrase in phrases)


def _detect_invoice_kind(text: str) -> str:
    """Classify sample invoice text into one of the known demo scenarios."""
    lowered = text.lower()
    if _contains_any(lowered, ("rajesh textiles", "cotton woven fabric", "rt/exp/2025/0347")):
        return "valid"
    if _contains_any(lowered, ("punjab agri", "basmati rice", "approx $32k", "premium grade")):
        return "missing_hs"
    if _contains_any(lowered, ("steelcraft", "steel reinforcement bars", "sci/2025/1082")):
        return "overweight"
    return "generic"


def mock_extract(pdf_text: str) -> ExtractedShipmentData:
    """Return deterministic extraction results for the bundled sample invoices."""
    kind = _detect_invoice_kind(pdf_text)

    if kind == "valid":
        return ExtractedShipmentData(
            shipper=Address(
                company_name="Rajesh Textiles Pvt Ltd",
                address="#42 Anna Salai, Chennai, India",
                country="India",
                country_code="IN",
                contact_phone="+91-44-28520000",
            ),
            consignee=Address(
                company_name="Al Fahim Trading LLC",
                address="Al Quoz Industrial Area, Dubai, UAE",
                country="United Arab Emirates",
                country_code="AE",
                contact_phone="+971-4-3380000",
            ),
            origin_port="Chennai Port",
            destination_port="Jebel Ali",
            line_items=[
                LineItem(
                    description="Cotton woven fabric",
                    quantity=500,
                    unit_of_measurement="Bales",
                    gross_weight_kg=12500,
                    net_weight_kg=11800,
                    declared_value=45000,
                    currency="USD",
                    country_of_origin="India",
                    hs_code="520942",
                )
            ],
            container_type="DRY",
            container_size="20FT",
            documents_mentioned=[
                "Commercial Invoice",
                "Packing List",
                "Bill of Lading",
                "Certificate of Origin",
            ],
            invoice_number="RT/EXP/2025/0347",
            invoice_date="2025-03-25",
        )

    if kind == "missing_hs":
        return ExtractedShipmentData(
            shipper=Address(
                company_name="Punjab Agri Exports",
                address="GT Road, Lahore",
                country="Pakistan",
                country_code="PK",
            ),
            consignee=Address(
                company_name="Gulf Fresh Foods",
                address="Industrial Area 4, Sharjah",
                country="United Arab Emirates",
                country_code="AE",
            ),
            origin_port="Karachi Port",
            destination_port="Jebel Ali",
            line_items=[
                LineItem(
                    description="Basmati rice - premium grade",
                    quantity=600,
                    unit_of_measurement="Bags",
                    gross_weight_kg=18000,
                    declared_value=32000,
                    currency="USD",
                    country_of_origin="Pakistan",
                    hs_code=None,
                )
            ],
            container_type="DRY",
            container_size="40FT",
            documents_mentioned=["invoice attached"],
            invoice_number=None,
            invoice_date=None,
        )

    if kind == "overweight":
        return ExtractedShipmentData(
            shipper=Address(
                company_name="SteelCraft Industries",
                address="Andheri East, Mumbai, India",
                country="India",
                country_code="IN",
                contact_phone="+91-22-26300000",
            ),
            consignee=Address(
                company_name="Emirates Construction Materials",
                address="Musaffah, Abu Dhabi, UAE",
                country="United Arab Emirates",
                country_code="AE",
                contact_phone="+971-2-5550000",
            ),
            origin_port="Nhava Sheva",
            destination_port="Abu Dhabi",
            line_items=[
                LineItem(
                    description="Steel reinforcement bars",
                    quantity=2800,
                    unit_of_measurement="Pcs",
                    gross_weight_kg=35000,
                    net_weight_kg=34200,
                    declared_value=28000,
                    currency="USD",
                    country_of_origin="India",
                    hs_code="721420",
                )
            ],
            container_type="DRY",
            container_size="20FT",
            documents_mentioned=[
                "Commercial Invoice",
                "Packing List",
                "Bill of Lading",
            ],
            invoice_number="SCI/2025/1082",
            invoice_date="2025-03-28",
        )

    return ExtractedShipmentData(
        shipper=Address(
            company_name="Unknown Shipper",
            address="Unknown address",
            country="Unknown",
            country_code="XX",
        ),
        consignee=Address(
            company_name="Unknown Consignee",
            address="Unknown address",
            country="Unknown",
            country_code="XX",
        ),
        line_items=[
            LineItem(
                description="General cargo",
                quantity=1,
                unit_of_measurement="Lot",
                declared_value=1,
                currency="USD",
            )
        ],
        documents_mentioned=[],
    )


def mock_hs_classify(description: str) -> Tuple[str, str, float]:
    """Return a stable HS-code match for common demo cargo descriptions."""
    lowered = description.lower()
    mapping = (
        (("cotton", "fabric", "denim"), ("520942", "Denim fabric, cotton, weighing more than 200 g/m2", 0.98)),
        (("rice", "basmati"), ("100630", "Semi-milled or wholly milled rice", 0.97)),
        (("steel", "reinforcement", "bars"), ("721420", "Bars and rods of iron or non-alloy steel, with deformations", 0.99)),
        (("laptop", "computer"), ("847130", "Portable automatic data processing machines", 0.94)),
        (("mobile", "phone"), ("851713", "Smartphones and other cellular network telephones", 0.94)),
        (("tea",), ("090240", "Black tea, fermented or partly fermented", 0.92)),
        (("coffee",), ("090121", "Roasted coffee, not decaffeinated", 0.92)),
        (("tile", "ceramic"), ("690721", "Ceramic paving and wall tiles", 0.93)),
    )

    for keywords, result in mapping:
        if any(keyword in lowered for keyword in keywords):
            return result

    return ("000000", "Unknown HS classification", 0.2)


def mock_compliance(data: Dict) -> ComplianceResult:
    """Return deterministic compliance decisions for known demo scenarios."""
    shipper_name = str(data.get("shipper", {}).get("company_name", "")).lower()
    descriptions = " ".join(
        str(item.get("description", "")).lower() for item in data.get("line_items", [])
    )
    line_items: List[Dict] = list(data.get("line_items", []))
    first_item = line_items[0] if line_items else {}
    documents = {str(doc).lower() for doc in data.get("documents_mentioned", [])}

    def has_document(name: str) -> bool:
        return name.lower() in documents

    def compliant_response() -> ComplianceResult:
        return ComplianceResult(
            is_compliant=True,
            issues=[],
            error_message="",
        )

    if "rajesh textiles" in shipper_name or "cotton woven fabric" in descriptions:
        return compliant_response()

    if "punjab agri" in shipper_name or "basmati rice" in descriptions:
        issues = []
        if not first_item.get("hs_code"):
            issues.append("Please provide the HS code for the basmati rice cargo line.")
        if first_item.get("net_weight_kg") in (None, 0):
            issues.append("Please confirm the net weight in kilograms.")
        if first_item.get("declared_value") in (None, 0) or first_item.get("currency") not in ("USD", "AED"):
            issues.append("Please provide the exact declared value and confirm the currency.")
        missing_docs = []
        if not has_document("Packing List"):
            missing_docs.append("Packing List")
        if not has_document("Bill of Lading"):
            missing_docs.append("Bill of Lading")
        if missing_docs:
            issues.append("Please include the %s." % " and ".join(missing_docs))

        if not issues:
            return compliant_response()

        return ComplianceResult(
            is_compliant=False,
            issues=issues,
            error_message="; ".join(issues),
        )

    if "steelcraft" in shipper_name or "steel reinforcement bars" in descriptions:
        gross_weight = float(first_item.get("gross_weight_kg") or 0)
        container_size = str(data.get("container_size", "")).upper()
        container_type = str(data.get("container_type", "")).upper()
        max_weight = 0
        if container_type == "DRY" and container_size == "20FT":
            max_weight = 28000
        elif container_type == "DRY" and container_size == "40FT":
            max_weight = 30480

        issues = []
        if max_weight and gross_weight > max_weight:
            issues.append(
                "Gross weight %.0f kg exceeds the %s %s limit of %.0f kg. Use a larger container or split the shipment."
                % (gross_weight, container_size, container_type, max_weight)
            )

        if not issues:
            return compliant_response()

        return ComplianceResult(
            is_compliant=False,
            issues=issues,
            error_message=issues[0],
        )

    issues = []
    for item in data.get("line_items", []):
        if not item.get("hs_code"):
            issues.append(f"Missing HS code for cargo line: {item.get('description', 'Unknown item')}.")
        if item.get("gross_weight_kg") in (None, 0):
            issues.append(f"Missing gross weight for cargo line: {item.get('description', 'Unknown item')}.")
        if item.get("declared_value") in (None, 0):
            issues.append(f"Missing declared value for cargo line: {item.get('description', 'Unknown item')}.")

    return ComplianceResult(
        is_compliant=not issues,
        issues=issues,
        error_message="; ".join(issues),
    )
