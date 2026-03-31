"""FAISS vector store for HS code classification, PDF extraction, and customs rules context."""

import json
import logging
from pathlib import Path
from typing import Dict, List, Tuple

import pdfplumber
from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────
_BASE_DIR = Path(__file__).resolve().parent
_DATA_DIR = _BASE_DIR / "data"
_HS_CODES_PATH = _DATA_DIR / "hs_codes.json"
_CUSTOMS_RULES_PATH = _DATA_DIR / "customs_rulebook.json"
_FAISS_INDEX_DIR = _BASE_DIR / ".faiss_index"


# ───────────────────────────────────────────────────────────
# PART B — FAISS Vector Store for HS Code Classification
# ───────────────────────────────────────────────────────────


def _load_hs_codes() -> List[Dict[str, str]]:
    """Load the HS codes dataset from data/hs_codes.json."""
    with open(_HS_CODES_PATH, "r") as f:
        return json.load(f)


def build_faiss_index(force_rebuild: bool = False) -> FAISS:
    """Build (or load from disk) a FAISS vector store over HS code descriptions.

    Uses OpenAI ``text-embedding-3-small`` embeddings via LangChain.
    The index is persisted to ``.faiss_index/`` so subsequent calls skip
    the embedding step entirely.

    Args:
        force_rebuild: If True, rebuild even if a saved index exists.

    Returns:
        A LangChain FAISS vectorstore ready for similarity search.
    """
    embeddings = OpenAIEmbeddings(model="text-embedding-3-small")

    # Try loading a previously saved index
    if not force_rebuild and _FAISS_INDEX_DIR.exists():
        try:
            vectorstore = FAISS.load_local(
                str(_FAISS_INDEX_DIR),
                embeddings,
                allow_dangerous_deserialization=True,
            )
            logger.info("Loaded existing FAISS index from %s", _FAISS_INDEX_DIR)
            return vectorstore
        except Exception:
            logger.warning("Failed to load saved FAISS index — rebuilding.")

    # Build from scratch
    hs_codes = _load_hs_codes()
    texts = [entry["description"] for entry in hs_codes]
    metadatas = [{"code": entry["code"], "description": entry["description"]} for entry in hs_codes]

    logger.info("Building FAISS index over %d HS codes …", len(hs_codes))
    vectorstore = FAISS.from_texts(texts, embeddings, metadatas=metadatas)

    # Persist so we don't re-embed next time
    _FAISS_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    vectorstore.save_local(str(_FAISS_INDEX_DIR))
    logger.info("FAISS index saved to %s", _FAISS_INDEX_DIR)

    return vectorstore


def classify_hs_code(
    item_description: str,
    vectorstore: FAISS,
) -> Tuple[str, str, float]:
    """Find the best-matching HS code for a cargo line item description.

    Args:
        item_description: Free-text cargo description (e.g. "cotton fabric").
        vectorstore: A FAISS vectorstore built by :func:`build_faiss_index`.

    Returns:
        A tuple of ``(matched_hs_code, matched_description, confidence)``
        where confidence = 1 / (1 + L2_distance), range (0, 1].
    """
    results = vectorstore.similarity_search_with_score(item_description, k=1)
    if not results:
        return ("000000", "Unknown", 0.0)

    doc, distance = results[0]
    code = doc.metadata["code"]
    description = doc.metadata["description"]
    confidence = 1.0 / (1.0 + distance)

    return (code, description, confidence)


# ───────────────────────────────────────────────────────────
# PART C — PDF Text Extraction
# ───────────────────────────────────────────────────────────


def extract_pdf_text(pdf_path: str) -> str:
    """Extract all text from a PDF file using pdfplumber.

    Args:
        pdf_path: Absolute or relative path to the PDF file.

    Returns:
        Concatenated text from all pages, or an empty string on failure.
    """
    try:
        pages_text: List[str] = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    pages_text.append(text)
        full_text = "\n\n".join(pages_text)
        logger.info("Extracted %d chars from %d pages: %s", len(full_text), len(pages_text), pdf_path)
        return full_text
    except Exception as exc:
        logger.error("Failed to extract text from %s: %s", pdf_path, exc)
        return ""


# ───────────────────────────────────────────────────────────
# PART D — Customs Rules Context
# ───────────────────────────────────────────────────────────


def load_customs_rules() -> Dict:
    """Load and return data/customs_rulebook.json as a Python dict."""
    with open(_CUSTOMS_RULES_PATH, "r") as f:
        return json.load(f)


def get_rules_as_text() -> str:
    """Format the customs rulebook into a readable string for LLM prompts.

    This is injected into the compliance-validation prompt so GPT-4o
    can check every shipment field against the Jebel Ali rules.
    """
    rules = load_customs_rules()
    sections: List[str] = []

    sections.append(f"PORT: {rules['port']} | OPERATOR: {rules['operator']} | VERSION: {rules['version']}")
    sections.append("")

    # Required fields
    req = rules.get("required_fields", {})
    sections.append("=== REQUIRED FIELDS ===")
    for category, info in req.items():
        if isinstance(info, dict):
            fields = info.get("fields", [])
            notes = info.get("notes", "")
            sections.append(f"  {category.upper()}: {', '.join(fields)}")
            if notes:
                sections.append(f"    Note: {notes}")
        else:
            sections.append(f"  {category.upper()}: {info}")
    sections.append("")

    # HS code rules
    hs_rules = rules.get("hs_code_rules", {})
    sections.append("=== HS CODE RULES ===")
    for key, val in hs_rules.items():
        if isinstance(val, list):
            sections.append(f"  {key}: {'; '.join(val)}")
        else:
            sections.append(f"  {key}: {val}")
    sections.append("")

    # Weight limits
    wl = rules.get("weight_limits", {})
    sections.append("=== WEIGHT LIMITS ===")
    for container, limits in wl.items():
        parts = [f"{k}={v}" for k, v in limits.items()]
        sections.append(f"  {container}: {', '.join(parts)}")
    sections.append("")

    # Restricted items
    restricted = rules.get("restricted_items", {})
    sections.append("=== RESTRICTED ITEMS ===")
    if isinstance(restricted, dict):
        for category, items in restricted.items():
            sections.append(f"  {category.upper()}:")
            for item in items:
                sections.append(f"    - {item}")
    sections.append("")

    # Value declaration rules
    val_rules = rules.get("value_declaration_rules", {})
    sections.append("=== VALUE DECLARATION RULES ===")
    for key, val in val_rules.items():
        sections.append(f"  {key}: {val}")
    sections.append("")

    # Documentation rules
    doc_rules = req.get("documentation", {})
    if doc_rules:
        sections.append("=== DOCUMENTATION RULES ===")
        required_docs = doc_rules.get("required", [])
        sections.append(f"  Always required: {', '.join(required_docs)}")
        conditional = doc_rules.get("conditional", {})
        if conditional:
            sections.append("  Conditional:")
            for doc, reason in conditional.items():
                sections.append(f"    - {doc}: {reason}")
    sections.append("")

    # Wood packaging rules
    wood = rules.get("wood_packaging_rules", {})
    if wood:
        sections.append("=== WOOD PACKAGING RULES ===")
        sections.append(f"  Applies to: {wood.get('applies_to', '')}")
        sections.append(f"  Requirement: {wood.get('requirement', '')}")
    sections.append("")

    # Reefer container rules
    reefer = rules.get("reefer_container_rules", {})
    if reefer:
        sections.append("=== REEFER CONTAINER RULES ===")
        sections.append(f"  Applies to: {reefer.get('applies_to', '')}")
        temp_ranges = reefer.get("temperature_ranges", {})
        for cat, temps in temp_ranges.items():
            sections.append(f"    {cat}: {temps['min_celsius']}°C to {temps['max_celsius']}°C")
    sections.append("")

    # Advance cargo declaration
    acd = rules.get("advance_cargo_declaration", {})
    if acd:
        sections.append("=== ADVANCE CARGO DECLARATION ===")
        sections.append(f"  {acd.get('requirement', '')}")
        sections.append(f"  Late penalty: {acd.get('late_submission_penalty', '')}")

    return "\n".join(sections)


# ───────────────────────────────────────────────────────────
# Quick self-test when run directly
# ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import config  # noqa: F401 — validates OPENAI_API_KEY

    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    print("\n--- Building FAISS index ---")
    vs = build_faiss_index(force_rebuild=True)

    test_queries = ["cotton fabric", "basmati rice", "steel bars"]
    print("\n--- HS Code Classification ---")
    for query in test_queries:
        code, desc, conf = classify_hs_code(query, vs)
        print(f"  '{query}' -> {code} ({desc})  confidence={conf:.4f}")

    print("\n--- Rules context (first 500 chars) ---")
    rules_text = get_rules_as_text()
    print(rules_text[:500])
    print(f"  ... ({len(rules_text)} chars total)")
