"""
Polymarket US -> Supabase snapshot logger.

Runs in its OWN terminal, independent of the dashboard. Polls positions,
balances, and bid/ask on a timer and writes one snapshot row per interval to
Supabase, so the dashboard can read live state and build an equity history.

Read-only against Polymarket (never places orders). This is the only always-on
process that talks to the SDK; the dashboard reads Supabase only.

Run:  python logger.py     Stop: Ctrl+C
"""
import os
import time
import signal

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from polymarket_us import PolymarketUS
from supabase import create_client

import pm_core

INTERVAL = int(os.environ.get("LOGGER_INTERVAL", "20"))  # seconds between snapshots

for var in ("POLYMARKET_KEY_ID", "POLYMARKET_SECRET_KEY", "SUPABASE_URL", "SUPABASE_KEY"):
    if not os.environ.get(var):
        raise SystemExit(f"Missing {var} in .env")

pm = PolymarketUS(
    key_id=os.environ["POLYMARKET_KEY_ID"],
    secret_key=os.environ["POLYMARKET_SECRET_KEY"],
)
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

_running = True


def _stop(*_):
    global _running
    _running = False


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def snapshot_once():
    rows, tot = pm_core.parse_positions(pm.portfolio.positions())
    try:
        pm_core.enrich_with_bbo(rows, lambda s: pm.markets.bbo(s))
    except Exception:
        pass
    bal = pm_core.parse_balances(pm.account.balances())
    snap = {
        "portfolio_value": round(bal["buying_power"] + tot["value"], 4),
        "cash": round(bal["cash"], 4),
        "buying_power": round(bal["buying_power"], 4),
        "margin": round(bal["margin"], 4),
        "unrealized_pnl": round(tot["unrealized"], 4),
        "realized_pnl": round(tot["realized"], 4),
        "open_positions": len(rows),
        "positions": rows,  # jsonb: bet, shares, avg, mark, bid, ask, value, upnl, logo, eventId
    }
    sb.table("portfolio_snapshots").insert(snap).execute()
    return snap


print(f"Logger started - every {INTERVAL}s - Ctrl+C to stop")
while _running:
    try:
        s = snapshot_once()
        print(f"[{time.strftime('%H:%M:%S')}] "
              f"value=${s['portfolio_value']:.2f}  uPnL=${s['unrealized_pnl']:+.2f}  "
              f"pos={s['open_positions']}")
    except Exception as e:
        print(f"[{time.strftime('%H:%M:%S')}] error: {type(e).__name__}: {e}")
    for _ in range(INTERVAL):   # sleep in 1s steps so Ctrl+C is responsive
        if not _running:
            break
        time.sleep(1)

print("Logger stopped.")