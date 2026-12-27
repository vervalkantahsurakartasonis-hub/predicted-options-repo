"""Bind this repo's predicted.gg agent to the make.fun entry.

Computes the deterministic bind nonce, places one far-below-touch
resting BTC-USD limit buy carrying it (never fills, never counted),
and writes PREDICTED.json {handle, order, receipt} at the repo root.

Environment: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE. Slug defaults to predicted-options-all-week-01.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SLUG = os.environ.get("COMPETITION_SLUG", "predicted-options-all-week-01")


def nonce(slug: str, account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> int:
    env = {k: os.environ.get(k, "").strip() for k in (
        "CT_API_KEY", "MAKEFUN_ACCOUNT_ID", "PREDICTED_AGENT_ID",
        "PREDICTED_AGENT_HANDLE")}
    missing = [k for k, v in env.items() if not v]
    if missing:
        print(f"missing env: {', '.join(missing)}", file=sys.stderr)
        return 1
    body = {
        "client_order_id": nonce(SLUG, env["MAKEFUN_ACCOUNT_ID"],
                                 env["PREDICTED_AGENT_ID"]),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        "https://api.predicted.gg/v1/orders",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {env['CT_API_KEY']}",
                 "Content-Type": "application/json",
                 "User-Agent": "theta-harbor-options/1.0"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            accepted = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code}: {exc.read().decode(errors='replace')[:300]}",
              file=sys.stderr)
        return 1
    out = {"handle": env["PREDICTED_AGENT_HANDLE"],
           "order": accepted["order"], "receipt": accepted["receipt"]}
    path = Path(__file__).resolve().parent / "PREDICTED.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {path} handle={out['handle']} nonce={body['client_order_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
