#!/usr/bin/env bash
# RetailVision AI — quick start script
# Run this to get the platform up and running in under 5 minutes.

set -e
cd "$(dirname "$0")"

echo "=== RetailVision AI — Quick Start ==="
echo ""

# 1. Install dependencies
echo "[1/5] Installing Python dependencies..."
pip install -r requirements.txt 2>&1 | tail -3

# 2. Run migrations
echo ""
echo "[2/5] Applying database migrations..."
python manage.py migrate 2>&1 | tail -5

# 3. Seed demo data
echo ""
echo "[3/5] Seeding demo data (organization, store, cameras, 30 days of analytics)..."
python manage.py seed_demo

# 4. Create superuser (optional)
echo ""
echo "[4/5] Creating superuser (admin / admin)..."
DJANGO_SUPERUSER_PASSWORD=admin python manage.py createsuperuser --noinput --username admin --email admin@retailvision.ai 2>/dev/null || echo "  Superuser already exists."

# 5. Start the server
echo ""
echo "[5/5] Starting the development server on port 3000..."
echo ""
echo "=== Ready! ==="
echo ""
echo "  Dashboard:  http://localhost:3000"
echo "  Login:      demo / demo1234"
echo "  Admin:      http://localhost:3000/admin/  (admin / admin)"
echo ""
echo "  To run the edge device client (synthetic source for testing):"
echo "    python manage.py run_edge --duration 120"
echo ""
echo "  To connect a real CCTV camera:"
echo "    python -m edge_client --rtsp rtsp://... --api-key rv_demo_api_key_metromart_0001 --store-id 1 --camera-id 1"
echo ""
python manage.py runserver 0.0.0.0:3000
