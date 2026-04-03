"""Pydantic v2 schemas and LangGraph state definition for TradeSync AI."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from typing_extensions import TypedDict


# ─────────────────────────────────────────────────────────
# Pydantic Models — strict schema for LLM structured output
# ─────────────────────────────────────────────────────────


class Address(BaseModel):
    """Shipper or consignee address block."""

    company_name: str = Field(description="Legal company or individual name")
    address: str = Field(description="Full street address")
    country: str = Field(description="Country name")
    country_code: str = Field(description="ISO 3166-1 alpha-2 country code (e.g. IN, AE)")
    contact_phone: Optional[str] = Field(default=None, description="Contact phone number")
    contact_email: Optional[str] = Field(default=None, description="Contact email address")


class LineItem(BaseModel):
    """A single cargo line item from the invoice."""

    description: str = Field(description="Cargo description from the invoice")
    quantity: float = Field(description="Number of units")
    unit_of_measurement: str = Field(description="Unit of measurement (e.g. Bales, Bags, Pcs)")
    gross_weight_kg: Optional[float] = Field(
        default=None, description="Gross weight in kilograms"
    )
    net_weight_kg: Optional[float] = Field(
        default=None, description="Net weight in kilograms"
    )
    declared_value: Optional[float] = Field(
        default=None, description="Declared monetary value"
    )
    currency: str = Field(default="USD", description="Currency code (USD, AED, etc.)")
    country_of_origin: Optional[str] = Field(
        default=None, description="Country where goods were produced"
    )
    hs_code: Optional[str] = Field(
        default=None,
        description="HS customs code declared on the invoice (6-8 digits). May be absent.",
    )
    hs_code_matched: Optional[str] = Field(
        default=None,
        description="HS code assigned by FAISS vector similarity search",
    )
    hs_code_confidence: Optional[float] = Field(
        default=None,
        description="FAISS similarity score for the matched HS code (0-1)",
    )

    @field_validator("hs_code", "hs_code_matched")
    @classmethod
    def validate_hs_code(cls, v: Optional[str]) -> Optional[str]:
        """HS code must be 6-8 digits if provided."""
        if v is not None:
            v = v.strip()
            if not re.fullmatch(r"\d{6,8}", v):
                raise ValueError(f"HS code must be 6-8 digits, got '{v}'")
        return v

    @field_validator("gross_weight_kg", "net_weight_kg")
    @classmethod
    def weight_must_be_positive(cls, v: Optional[float]) -> Optional[float]:
        """Weights must be greater than zero if provided."""
        if v is not None and v <= 0:
            raise ValueError("Weight must be greater than 0")
        return v

    @field_validator("declared_value")
    @classmethod
    def value_must_be_positive(cls, v: Optional[float]) -> Optional[float]:
        """Declared value must be greater than zero if provided."""
        if v is not None and v <= 0:
            raise ValueError("Declared value must be greater than 0")
        return v

    @field_validator("quantity")
    @classmethod
    def quantity_must_be_positive(cls, v: float) -> float:
        """Quantity must be greater than zero."""
        if v <= 0:
            raise ValueError("Quantity must be greater than 0")
        return v


class ExtractedShipmentData(BaseModel):
    """Structured data extracted from a raw invoice PDF by GPT-4o."""

    shipper: Address
    consignee: Address
    origin_port: Optional[str] = Field(default=None, description="Port of loading")
    destination_port: Optional[str] = Field(default=None, description="Port of discharge")
    line_items: List[LineItem] = Field(description="List of cargo line items")
    container_type: Optional[str] = Field(
        default=None, description="Container type (DRY, REEFER, etc.)"
    )
    container_size: Optional[str] = Field(
        default=None, description="Container size (20FT, 40FT, etc.)"
    )
    documents_mentioned: List[str] = Field(
        default_factory=list, description="Documents referenced in the invoice"
    )
    invoice_number: Optional[str] = Field(default=None, description="Invoice reference number")
    invoice_date: Optional[str] = Field(default=None, description="Invoice date as written")


class ComplianceResult(BaseModel):
    """Output of the compliance validation node (GPT-4o + customs rulebook)."""

    is_compliant: bool = Field(description="Whether the shipment passes all customs rules")
    issues: List[str] = Field(
        default_factory=list,
        description="Human-readable list of compliance violations or missing data",
    )
    error_message: str = Field(
        default="",
        description="Email-ready message summarising issues for the SME",
    )


class BookingPayload(BaseModel):
    """Final structured JSON payload for DP World's booking system."""

    booking_reference: str = Field(description="Auto-generated unique booking ID (e.g. TS-20250330-001)")
    invoice_id: str = Field(default="", description="Unique invoice identifier (e.g. INV-20260403-A1B2C3)")
    shipper: Address
    consignee: Address
    cargo_lines: List[LineItem]
    container_type: str = Field(description="Container type (DRY, REEFER, etc.)")
    container_size: str = Field(description="Container size (20FT, 40FT, etc.)")
    documents_verified: List[str] = Field(description="List of verified document types")
    compliance_status: str = Field(default="CLEARED")
    clearance_timestamp: str = Field(description="ISO 8601 datetime of clearance")
    tradesync_audit_id: str = Field(description="Unique audit trail ID")


class BookingResponse(BaseModel):
    """Response from the mock DP World API after a booking is submitted."""

    status: str = Field(description="Acceptance status (e.g. 'accepted')")
    dpworld_reference: str = Field(description="DP World reference number")
    estimated_processing_time: str = Field(description="Estimated processing duration")
    message: str = Field(description="Human-readable confirmation message")


# ─────────────────────────────────────────────────────────
# Dataclass — incoming email metadata
# ─────────────────────────────────────────────────────────


@dataclass
class IncomingEmail:
    """Metadata and content for an email received via IMAP."""

    sender: str
    subject: str
    body: str
    message_id: str
    in_reply_to: Optional[str] = None
    references: Optional[str] = None
    imap_uid: Optional[str] = None
    pdf_paths: List[str] = field(default_factory=list)
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# ─────────────────────────────────────────────────────────
# LangGraph State — flows through every node
# ─────────────────────────────────────────────────────────


class TradeState(TypedDict, total=False):
    """Shared state object for the LangGraph pipeline."""

    # Email input
    raw_email_body: str
    sender_email: str
    message_id: str

    # Invoice identification
    invoice_id: str
    source_filename: str

    # After PDF extraction
    pdf_text: str

    # After Node 1: ingest_and_extract
    extracted_data: Dict[str, Any]

    # After Node 2: classify_hs_codes
    hs_enriched_data: Dict[str, Any]

    # After Node 3: validate_compliance
    is_compliant: bool
    missing_info_requests: List[str]

    # Self-heal tracking
    follow_up_count: int
    thread_references: str
    thread_reference_id: str

    # After Node 5: push_to_ledger
    final_payload: Dict[str, Any]
    approval_confirmation_message_id: str
    approval_confirmation_sent_at: str
    approval_dpworld_reference: str

    # UI / logging
    processing_status: str

    # Internal — not serialized
    demo_mode: bool
    _ui: Any
