"""Utilities for applying simple email reply corrections to shipment data."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Tuple

_HS_CODE_PATTERN = re.compile(r"\bhs(?:\s+code)?\b[^\d]{0,12}(\d{6,8})", re.IGNORECASE)
_NET_WEIGHT_PATTERN = re.compile(
    r"\bnet(?:\s+weight)?\b[^\d]{0,12}([\d,]+(?:\.\d+)?)\s*(?:kg|kgs|kilograms)\b",
    re.IGNORECASE,
)
_GROSS_WEIGHT_PATTERN = re.compile(
    r"\bgross(?:\s+weight)?\b[^\d]{0,12}([\d,]+(?:\.\d+)?)\s*(?:kg|kgs|kilograms)\b",
    re.IGNORECASE,
)
_VALUE_PATTERN = re.compile(
    r"\b(?:declared\s+value|value)\b[^0-9$]{0,20}\$?\s*([\d,]+(?:\.\d+)?)\s*(usd|aed)?\b",
    re.IGNORECASE,
)
_QUANTITY_PATTERN = re.compile(
    r"\b(?:quantity|qty)\b[^\d]{0,12}([\d,]+(?:\.\d+)?)\s*(bags|bales|pcs|pieces|bundles|pallets|cartons)?\b",
    re.IGNORECASE,
)
_SHIPPER_PHONE_PATTERN = re.compile(
    r"\bshipper(?:\s+phone)?\b[^+\d]{0,12}(\+?[\d\s\-()]{7,})",
    re.IGNORECASE,
)
_CONSIGNEE_PHONE_PATTERN = re.compile(
    r"\bconsignee(?:\s+phone)?\b[^+\d]{0,12}(\+?[\d\s\-()]{7,})",
    re.IGNORECASE,
)
_DOC_MENTIONS = {
    "Packing List": ("packing list",),
    "Bill of Lading": ("bill of lading", "b/l", "bol"),
    "Certificate of Origin": ("certificate of origin",),
    "Commercial Invoice": ("commercial invoice", "invoice attached"),
}


def _to_number(raw: str) -> float:
    """Convert a formatted number string to a float."""
    return float(raw.replace(",", "").strip())


def _normalize_phone(raw: str) -> str:
    """Collapse extra whitespace in phone values."""
    return " ".join(raw.strip().split())


def _first_line_item(data: Dict[str, Any]) -> Dict[str, Any]:
    """Return the first line item dict, creating one when absent."""
    line_items = data.setdefault("line_items", [])
    if not line_items:
        line_items.append({})
    return line_items[0]


def _append_document(documents: List[str], name: str) -> bool:
    """Append a document name only once."""
    existing = {doc.lower() for doc in documents}
    if name.lower() in existing:
        return False
    documents.append(name)
    return True


def apply_reply_corrections(
    shipment_data: Dict[str, Any],
    reply_text: str,
) -> Tuple[Dict[str, Any], List[str]]:
    """Apply simple structured corrections from a reply email body.

    This targets the common self-heal cases from the demo:
    HS code, weights, declared value, docs, container details, and phones.
    """
    corrected = copy.deepcopy(shipment_data or {})
    updates: List[str] = []
    body = (reply_text or "").strip()
    lowered = body.lower()

    if not body:
        return corrected, updates

    line_item = _first_line_item(corrected)

    hs_match = _HS_CODE_PATTERN.search(body)
    if hs_match:
        line_item["hs_code"] = hs_match.group(1)
        updates.append("line_items[0].hs_code")

    net_weight_match = _NET_WEIGHT_PATTERN.search(body)
    if net_weight_match:
        line_item["net_weight_kg"] = _to_number(net_weight_match.group(1))
        updates.append("line_items[0].net_weight_kg")

    gross_weight_match = _GROSS_WEIGHT_PATTERN.search(body)
    if gross_weight_match:
        line_item["gross_weight_kg"] = _to_number(gross_weight_match.group(1))
        updates.append("line_items[0].gross_weight_kg")

    value_match = _VALUE_PATTERN.search(body)
    if value_match:
        line_item["declared_value"] = _to_number(value_match.group(1))
        updates.append("line_items[0].declared_value")
        currency = (value_match.group(2) or "").upper()
        if currency:
            line_item["currency"] = currency
            updates.append("line_items[0].currency")

    quantity_match = _QUANTITY_PATTERN.search(body)
    if quantity_match:
        line_item["quantity"] = _to_number(quantity_match.group(1))
        updates.append("line_items[0].quantity")
        unit = quantity_match.group(2)
        if unit:
            normalized_unit = {
                "pieces": "Pcs",
                "pcs": "Pcs",
                "bags": "Bags",
                "bales": "Bales",
                "bundles": "Bundles",
                "pallets": "Pallets",
                "cartons": "Cartons",
            }.get(unit.lower(), unit.title())
            line_item["unit_of_measurement"] = normalized_unit
            updates.append("line_items[0].unit_of_measurement")

    if "20ft" in lowered:
        corrected["container_size"] = "20FT"
        updates.append("container_size")
    elif "40ft" in lowered:
        corrected["container_size"] = "40FT"
        updates.append("container_size")

    if "reefer" in lowered:
        corrected["container_type"] = "REEFER"
        updates.append("container_type")
    elif "dry" in lowered:
        corrected["container_type"] = "DRY"
        updates.append("container_type")

    documents = list(corrected.get("documents_mentioned", []))
    for document_name, phrases in _DOC_MENTIONS.items():
        if any(phrase in lowered for phrase in phrases):
            if _append_document(documents, document_name):
                updates.append("documents_mentioned")
    corrected["documents_mentioned"] = documents

    shipper_phone_match = _SHIPPER_PHONE_PATTERN.search(body)
    if shipper_phone_match:
        corrected.setdefault("shipper", {})["contact_phone"] = _normalize_phone(
            shipper_phone_match.group(1)
        )
        updates.append("shipper.contact_phone")

    consignee_phone_match = _CONSIGNEE_PHONE_PATTERN.search(body)
    if consignee_phone_match:
        corrected.setdefault("consignee", {})["contact_phone"] = _normalize_phone(
            consignee_phone_match.group(1)
        )
        updates.append("consignee.contact_phone")

    return corrected, updates
