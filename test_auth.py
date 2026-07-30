"""
Quick auth check for Polymarket US.

Run this FIRST:  python test_auth.py
If it prints your balances, your keys work and the dashboard functions.
"""
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from polymarket_us import PolymarketUS

key_id = os.environ.get("POLYMARKET_KEY_ID")
secret = os.environ.get("POLYMARKET_SECRET_KEY")

if not key_id or not secret:
    raise SystemExit(
        "Missing keys. Set POLYMARKET_KEY_ID and POLYMARKET_SECRET_KEY "
        "in a .env file (see .env.example) or export them in your shell."
    )

client = PolymarketUS(key_id=key_id, secret_key=secret)

print("Auth OK. Raw responses below.\n")
print("=== balances() ===")
print(client.account.balances())
print("\n=== portfolio.positions() ===")
print(client.portfolio.positions())

client.close()
