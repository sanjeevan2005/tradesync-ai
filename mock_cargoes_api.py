"""Mock DP World booking API — FastAPI server simulating the Cargoes platform.

Start separately before running main.py:
    uvicorn mock_cargoes_api:app --port 8000
"""

import random
import time

from fastapi import FastAPI
from rich.console import Console
from rich.panel import Panel

from models import BookingPayload, BookingResponse

app = FastAPI(title="DP World Mock Cargoes API", version="1.0.0")
console = Console()


@app.get("/api/v1/health")
def health_check() -> dict:
    """Simple health check endpoint."""
    return {"status": "healthy"}


@app.post("/api/v1/bookings", response_model=BookingResponse)
def create_booking(payload: BookingPayload) -> BookingResponse:
    """Accept a booking payload and return a mock confirmation."""

    # Simulate network latency
    time.sleep(1)

    dpworld_ref = f"DPW-{random.randint(100000, 999999)}"

    # Log with Rich
    cargo_summary = ", ".join(
        f"{item.description} ({item.quantity} {item.unit_of_measurement})"
        for item in payload.cargo_lines
    )
    panel_body = (
        f"[bold]Booking:[/bold] {payload.booking_reference}\n"
        f"[bold]DP World Ref:[/bold] {dpworld_ref}\n"
        f"[bold]Shipper:[/bold] {payload.shipper.company_name}\n"
        f"[bold]Consignee:[/bold] {payload.consignee.company_name}\n"
        f"[bold]Cargo:[/bold] {cargo_summary}\n"
        f"[bold]Container:[/bold] {payload.container_size} {payload.container_type}\n"
        f"[bold]Compliance:[/bold] {payload.compliance_status}\n"
        f"\n[green bold][OK] Booking accepted[/green bold]"
    )
    console.print(
        Panel(
            panel_body,
            title="New Booking Received",
            border_style="green",
        )
    )

    return BookingResponse(
        status="accepted",
        dpworld_reference=dpworld_ref,
        estimated_processing_time="2 hours",
        message="Booking received and queued for terminal processing",
    )

    console.print(
        Panel(
            f"[bold]Booking:[/bold] {payload.booking_reference}\n"
            f"[bold]DP World Ref:[/bold] {dpworld_ref}\n"
            f"[bold]Shipper:[/bold] {payload.shipper.company_name}\n"
            f"[bold]Consignee:[/bold] {payload.consignee.company_name}\n"
            f"[bold]Cargo:[/bold] {cargo_summary}\n"
            f"[bold]Container:[/bold] {payload.container_size} {payload.container_type}\n"
            f"[bold]Compliance:[/bold] {payload.compliance_status}\n"
            f"\n[green bold]✅ Booking accepted[/green bold]",
            title="📦 New Booking Received",
            border_style="green",
        )
    )

    return BookingResponse(
        status="accepted",
        dpworld_reference=dpworld_ref,
        estimated_processing_time="2 hours",
        message="Booking received and queued for terminal processing",
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
