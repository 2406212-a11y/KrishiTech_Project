"""Verify live data.gov.in AGMARKNET resource connectivity and field schema.

Usage:
    DATAGOV_API_KEY=... python scripts/verify_datagov.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.integrations.providers import LiveDataGov, ProviderRequestError  # noqa: E402


def main() -> int:
    api_key = os.environ.get("DATAGOV_API_KEY", "").strip()
    if not api_key:
        print("ERROR: DATAGOV_API_KEY environment variable is required.", file=sys.stderr)
        return 2

    resource_id = os.environ.get("DATAGOV_RESOURCE_ID", "9ef84268-d588-465a-a308-a864a43d0070").strip()
    base_url = os.environ.get("DATAGOV_BASE_URL", "https://api.data.gov.in").strip()

    client = LiveDataGov(api_key=api_key, base_url=base_url, resource_id=resource_id)
    try:
        res = client.latest(
            "Maharashtra",
            district="Pune",
            market="Pune(Pimpri)",
            commodity="Onion",
            offset=0,
            limit=5,
        )
    except ProviderRequestError as exc:
        print(f"FAILED: {exc} (status={exc.status_code})", file=sys.stderr)
        return 1

    print(f"OK: source={res.source} total={res.total} sample_count={len(res.records)}")
    if res.records:
        sample = res.records[0]
        print("Sample keys:", sorted(sample.keys()))
        print(
            "Sample values:",
            {
                "state": sample.get("state"),
                "district": sample.get("district"),
                "market": sample.get("market"),
                "commodity": sample.get("commodity"),
                "arrival_date": sample.get("arrival_date"),
                "modal_price": sample.get("modal_price"),
            },
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
