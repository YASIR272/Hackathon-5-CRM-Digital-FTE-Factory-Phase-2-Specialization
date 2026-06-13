"""Pytest config for the API unit suite.

The application modules use bare imports (`from config import settings`,
`import crud`) because uvicorn runs with the `services/api` directory as the
working dir / sys.path[0]. Replicate that here so the tests can import the
same way without a packaging change.
"""

import os
import sys

API_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if API_DIR not in sys.path:
    sys.path.insert(0, API_DIR)

# OTel bootstrap in main.py short-circuits cleanly when disabled; keep unit
# tests free of exporter side effects in case a test imports main.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
