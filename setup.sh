#!/usr/bin/env bash
# TradeSync AI — One-command setup script
set -euo pipefail

echo "══════════════════════════════════════════════"
echo "  TradeSync AI — Setup"
echo "══════════════════════════════════════════════"

# 1. Create virtual environment
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
else
    echo "Virtual environment already exists."
fi

# 2. Activate venv
source venv/bin/activate
echo "Activated venv: $(which python)"

# 3. Install dependencies
echo "Installing dependencies..."
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo "Dependencies installed."

# 4. Create .env if missing
if [ ! -f ".env" ]; then
    cat > .env <<'ENVEOF'
# TradeSync AI — Environment Variables
OPENAI_API_KEY=your-openai-api-key-here

# Email credentials (only needed for IMAP polling mode, not demo)
EMAIL_ADDRESS=your-email@gmail.com
EMAIL_PASSWORD=your-app-password
IMAP_SERVER=imap.gmail.com
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587

# Mock API
MOCK_API_URL=http://localhost:8000/api/v1/bookings

# Polling
POLL_INTERVAL_SECONDS=10
ENVEOF
    echo "Created .env — edit it with your API keys before running."
else
    echo ".env already exists."
fi

# 5. Create required directories
mkdir -p logs data/sample_invoices

# 6. Generate sample invoices if missing
if [ -z "$(ls data/sample_invoices/*.pdf 2>/dev/null)" ]; then
    echo "Generating sample invoices..."
    python generate_invoices.py
    echo "Sample invoices generated."
else
    echo "Sample invoices already exist."
fi

echo ""
echo "══════════════════════════════════════════════"
echo "  Setup complete!"
echo ""
echo "  Next steps:"
echo "    1. Edit .env with your OPENAI_API_KEY"
echo "    2. Start the mock API:  uvicorn mock_cargoes_api:app --port 8000"
echo "    3. Run the demo:        python main.py --demo"
echo "══════════════════════════════════════════════"
