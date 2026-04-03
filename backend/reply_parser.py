"""Utilities for applying simple email reply corrections to shipment data."""

from __future__ import annotations

import copy
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import config
from pydantic import BaseModel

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
_ITEM_NUMBER_PATTERN = re.compile(
    r"\b(?:item|line(?:\s+item)?|cargo(?:\s+line)?)\s*(\d+)(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)
_NUMBERED_ITEM_PATTERN = re.compile(
    r"\b(\d+)(?:st|nd|rd|th)\s+(?:item|line(?:\s+item)?|cargo(?:\s+line)?)\b",
    re.IGNORECASE,
)
_ITEM_ORDINAL_PATTERN = re.compile(
    r"\b(?:item|line(?:\s+item)?|cargo(?:\s+line)?|for|on|about)\s+the?\s*"
    r"(first|second|third|fourth|fifth)\b",
    re.IGNORECASE,
)
_ORDINAL_ITEM_PATTERN = re.compile(
    r"\b(first|second|third|fourth|fifth)\s+(?:item|line(?:\s+item)?|cargo(?:\s+line)?)\b",
    re.IGNORECASE,
)
_DOC_MENTIONS = {
    "Packing List": ("packing list",),
    "Bill of Lading": ("bill of lading", "b/l", "bol"),
    "Certificate of Origin": ("certificate of origin",),
    "Commercial Invoice": ("commercial invoice", "invoice attached"),
}
_ORDINAL_TO_INDEX = {
    "first": 0,
    "second": 1,
    "third": 2,
    "fourth": 3,
    "fifth": 4,
}
_DESCRIPTION_STOP_WORDS = {
    "and",
    "cargo",
    "container",
    "for",
    "grade",
    "item",
    "line",
    "of",
    "packed",
    "premium",
    "product",
    "shipment",
    "the",
    "type",
    "with",
}

logger = logging.getLogger(__name__)
_reply_target_llm = None
_reply_target_llm_ready = False


class ReplyTargetMatch(BaseModel):
    """Structured LLM output for selecting the corrected cargo line."""

    item_index: Optional[int] = None
    description_match: Optional[str] = None


def _to_number(raw: str) -> float:
    """Convert a formatted number string to a float."""
    return float(raw.replace(",", "").strip())


def _normalize_phone(raw: str) -> str:
    """Collapse extra whitespace in phone values."""
    return " ".join(raw.strip().split())


def _get_line_items(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return the mutable line item list, creating it when absent."""
    line_items = data.setdefault("line_items", [])
    return line_items


def _get_line_item(data: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Return the requested line item dict, creating placeholders when absent."""
    line_items = data.setdefault("line_items", [])
    while len(line_items) <= index:
        line_items.append({})
    return line_items[index]


def _append_document(documents: List[str], name: str) -> bool:
    """Append a document name only once."""
    existing = {doc.lower() for doc in documents}
    if name.lower() in existing:
        return False
    documents.append(name)
    return True


def _normalize_text(raw: str) -> str:
    """Normalize free text for lightweight matching."""
    return re.sub(r"[^a-z0-9]+", " ", (raw or "").lower()).strip()


def _description_tokens(description: str) -> List[str]:
    """Return meaningful description tokens for fuzzy item matching."""
    tokens = _normalize_text(description).split()
    return [
        token
        for token in tokens
        if len(token) >= 3 and token not in _DESCRIPTION_STOP_WORDS
    ]


def _resolve_target_from_explicit_reference(
    reply_text: str,
    line_items: List[Dict[str, Any]],
) -> Optional[int]:
    """Resolve an item index from phrases like 'second item' or 'item 2'."""
    count = len(line_items)
    if count <= 1:
        return 0 if count == 1 else None

    candidates: List[int] = []
    for pattern in (_ITEM_NUMBER_PATTERN, _NUMBERED_ITEM_PATTERN):
        for match in pattern.finditer(reply_text):
            index = int(match.group(1)) - 1
            if 0 <= index < count:
                candidates.append(index)

    for pattern in (_ITEM_ORDINAL_PATTERN, _ORDINAL_ITEM_PATTERN):
        for match in pattern.finditer(reply_text):
            index = _ORDINAL_TO_INDEX.get(match.group(1).lower())
            if index is not None and index < count:
                candidates.append(index)

    if len(set(candidates)) == 1:
        return candidates[0]
    return None


def _resolve_target_from_description(
    reply_text: str,
    line_items: List[Dict[str, Any]],
) -> Optional[int]:
    """Resolve a line item from description keywords mentioned in the reply."""
    body_normalized = _normalize_text(reply_text)
    if not body_normalized:
        return None
    body_tokens = set(body_normalized.split())

    best_index: Optional[int] = None
    best_score = 0
    tied = False

    for index, item in enumerate(line_items):
        description = str(item.get("description") or "").strip()
        if not description:
            continue

        normalized_description = _normalize_text(description)
        if normalized_description and normalized_description in body_normalized:
            score = 100 + len(normalized_description.split())
        else:
            tokens = _description_tokens(description)
            matched = [token for token in tokens if token in body_tokens]
            minimum_hits = min(2, len(tokens))
            if len(matched) < minimum_hits or minimum_hits == 0:
                continue
            score = len(set(matched))

        if score > best_score:
            best_index = index
            best_score = score
            tied = False
        elif score == best_score and score > 0:
            tied = True

    if tied:
        return None
    return best_index


def _field_presence_map(reply_text: str) -> Dict[str, bool]:
    """Capture which line-item fields are explicitly corrected in the reply."""
    return {
        "hs_code": bool(_HS_CODE_PATTERN.search(reply_text)),
        "net_weight_kg": bool(_NET_WEIGHT_PATTERN.search(reply_text)),
        "gross_weight_kg": bool(_GROSS_WEIGHT_PATTERN.search(reply_text)),
        "declared_value": bool(_VALUE_PATTERN.search(reply_text)),
        "quantity": bool(_QUANTITY_PATTERN.search(reply_text)),
    }


def _resolve_target_from_missing_fields(
    reply_text: str,
    line_items: List[Dict[str, Any]],
) -> Optional[int]:
    """Infer the intended line item when only one item lacks the corrected field."""
    if len(line_items) <= 1:
        return 0 if line_items else None

    candidate_indexes: set[int] = set()
    found_unique_candidate = False
    for field_name, present in _field_presence_map(reply_text).items():
        if not present:
            continue

        matching_indexes = {
            index
            for index, item in enumerate(line_items)
            if item.get(field_name) in (None, "")
        }
        if len(matching_indexes) != 1:
            continue

        found_unique_candidate = True
        if not candidate_indexes:
            candidate_indexes = set(matching_indexes)
        else:
            candidate_indexes &= matching_indexes

    if found_unique_candidate and len(candidate_indexes) == 1:
        return next(iter(candidate_indexes))
    return None


def _get_reply_target_llm():
    """Create the optional LLM used only for ambiguous multi-item replies."""
    global _reply_target_llm, _reply_target_llm_ready
    if not _reply_target_llm_ready:
        if config.OPENAI_API_KEY_CONFIGURED:
            from langchain_openai import ChatOpenAI

            _reply_target_llm = ChatOpenAI(
                model="gpt-4o-mini",
                temperature=0,
                api_key=config.OPENAI_API_KEY,
            )
        _reply_target_llm_ready = True
    return _reply_target_llm


def _resolve_target_with_llm(
    reply_text: str,
    line_items: List[Dict[str, Any]],
) -> Optional[int]:
    """Use an LLM to map an ambiguous correction reply to the correct line item."""
    if len(line_items) <= 1:
        return 0 if line_items else None

    llm = _get_reply_target_llm()
    if llm is None:
        return None

    prompt_lines = [
        "Identify which cargo line item an email correction refers to.",
        "Return item_index as a 0-based integer when the reply clearly targets one line item.",
        "Return description_match when the reply quotes or paraphrases the item description.",
        "If the target is unclear, return null for both fields.",
        "",
        "Reply body:",
        reply_text.strip() or "(empty)",
        "",
        "Line items:",
    ]
    for index, item in enumerate(line_items):
        prompt_lines.append(
            "%d: description=%r hs_code=%r net_weight_kg=%r gross_weight_kg=%r declared_value=%r quantity=%r"
            % (
                index,
                item.get("description"),
                item.get("hs_code"),
                item.get("net_weight_kg"),
                item.get("gross_weight_kg"),
                item.get("declared_value"),
                item.get("quantity"),
            )
        )

    try:
        result = llm.with_structured_output(ReplyTargetMatch).invoke(
            "\n".join(prompt_lines)
        )
    except Exception as exc:
        logger.warning("Reply target resolution via LLM failed: %s", exc)
        return None

    if result.item_index is not None and 0 <= result.item_index < len(line_items):
        return result.item_index
    if result.description_match:
        return _resolve_target_from_description(result.description_match, line_items)
    return None


def _resolve_line_item_index(
    shipment_data: Dict[str, Any],
    reply_text: str,
) -> Optional[int]:
    """Choose the correct line item for line-level corrections without guessing."""
    line_items = list(shipment_data.get("line_items") or [])
    if not line_items:
        return 0
    if len(line_items) == 1:
        return 0

    for resolver in (
        _resolve_target_from_explicit_reference,
        _resolve_target_from_description,
        _resolve_target_from_missing_fields,
        _resolve_target_with_llm,
    ):
        target_index = resolver(reply_text, line_items)
        if target_index is not None:
            return target_index

    return None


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

    target_index = _resolve_line_item_index(corrected, body)
    line_item = _get_line_item(corrected, target_index) if target_index is not None else None

    hs_match = _HS_CODE_PATTERN.search(body)
    if hs_match and line_item is not None:
        line_item["hs_code"] = hs_match.group(1)
        updates.append(f"line_items[{target_index}].hs_code")

    net_weight_match = _NET_WEIGHT_PATTERN.search(body)
    if net_weight_match and line_item is not None:
        line_item["net_weight_kg"] = _to_number(net_weight_match.group(1))
        updates.append(f"line_items[{target_index}].net_weight_kg")

    gross_weight_match = _GROSS_WEIGHT_PATTERN.search(body)
    if gross_weight_match and line_item is not None:
        line_item["gross_weight_kg"] = _to_number(gross_weight_match.group(1))
        updates.append(f"line_items[{target_index}].gross_weight_kg")

    value_match = _VALUE_PATTERN.search(body)
    if value_match and line_item is not None:
        line_item["declared_value"] = _to_number(value_match.group(1))
        updates.append(f"line_items[{target_index}].declared_value")
        currency = (value_match.group(2) or "").upper()
        if currency:
            line_item["currency"] = currency
            updates.append(f"line_items[{target_index}].currency")

    quantity_match = _QUANTITY_PATTERN.search(body)
    if quantity_match and line_item is not None:
        line_item["quantity"] = _to_number(quantity_match.group(1))
        updates.append(f"line_items[{target_index}].quantity")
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
            updates.append(f"line_items[{target_index}].unit_of_measurement")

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
