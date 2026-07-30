"""
Polymarket US — guarded order CLI (runs in its own process).

Market fill-now orders. A BUY is a dollar amount (cashOrderQty) like the app;
a SELL is a share count. Full exit uses close_position. Every order shows a
clean preview and requires you to type CONFIRM.

Run:  python trade.py
"""
import os
import sys
import time

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from polymarket_us import PolymarketUS
import pm_core

money = pm_core.money

SLIP_TICKS = 10   # market-order slippage tolerance (price ticks). Raise for surer fills.


def ask(prompt, default=""):
    return (input(prompt).strip() or default)


def confirm(msg):
    return input(msg + "  Type CONFIRM to proceed: ").strip() == "CONFIRM"


def fmt(x):
    return f"${x:,.2f}"


def slip(long_cur):
    return {"currentPrice": {"value": f"{long_cur:.4f}", "currency": "USD"}, "ticks": SLIP_TICKS}


def cancel_flow(client):
    data = pm_core.as_dict(client.orders.list())
    orders = data.get("orders") if isinstance(data.get("orders"), list) else []
    if not orders:
        print("No open orders."); return
    print("\nOpen orders:")
    for i, o in enumerate(orders):
        od = pm_core.as_dict(o)
        md = pm_core.as_dict(od.get("marketMetadata"))
        print(f"  [{i}] {md.get('outcome','?'):<20} {md.get('title', od.get('marketSlug','')):<30} "
              f"{money(od.get('quantity')):g} sh @ {money(od.get('price')):.4f}  "
              f"{od.get('state','')}  id {od.get('id')}")
    sel = ask("\nCancel which # (or 'all', blank to skip): ")
    if sel == "all":
        if confirm("Cancel ALL open orders?"):
            print(client.orders.cancel_all())
    elif sel.isdigit() and int(sel) < len(orders):
        od = pm_core.as_dict(orders[int(sel)])
        if confirm(f"Cancel order {od.get('id')}?"):
            print(client.orders.cancel(od.get("id"), {"marketSlug": od.get("marketSlug")}))


def preview_and_submit(client, params, is_long, action_label):
    """Preview (wrapped in 'request'), print a clean summary, confirm, then create (flat)."""
    try:
        preview = client.orders.preview({"request": params})
    except Exception as e:
        print(f"Preview failed: {type(e).__name__}: {e}")
        return
    o = pm_core.as_dict(pm_core.as_dict(preview).get("order", preview))
    outcome = pm_core.as_dict(o.get("marketMetadata")).get("outcome", "?")
    qty = money(o.get("quantity"))
    longpx = money(o.get("price")) or money(o.get("avgPx")) or 0.0
    yourpx = longpx if is_long else round(1 - longpx, 4) if longpx else 0.0
    fee = money(o.get("commissionNotionalTotalCollected"))
    state = o.get("state", "")

    print("\n  -- PREVIEW ------------------------------")
    print(f"   Action    {action_label}")
    print(f"   Outcome   {outcome}")
    print(f"   Quantity  {qty:g} shares")
    if longpx:
        print(f"   Price     ~{yourpx:.3f} your side  .  {longpx:.4f} long side")
    print(f"   Fee       {fmt(fee)}    State  {state}")
    print("  -----------------------------------------")

    if not confirm("\nSubmit this order?"):
        print("Cancelled -- nothing submitted."); return
    res = client.orders.create(params)          # create takes the order FLAT
    ro = pm_core.as_dict(res)
    oid = ro.get("id")
    print(f"\nSUBMITTED . id {oid}")
    # Market IOC orders execute asynchronously, so poll for the final state.
    for _ in range(8):
        time.sleep(1)
        try:
            od = pm_core.as_dict(client.orders.retrieve(oid))
        except Exception:
            break
        state = od.get("state", "")
        if state and state not in ("ORDER_STATE_PENDING_NEW", "ORDER_STATE_NEW"):
            filled = money(od.get("cumQuantity"))
            avg = money(od.get("avgPx"))
            px = (avg if is_long else round(1 - avg, 4)) if avg else 0.0
            print(f"  {state}  filled {filled:g} sh" + (f" @ ~{px:.3f}" if px else ""))
            break
    else:
        print("  Still pending after 8s -- check your app; it should fill or cancel shortly.")
    client.close()


def main():
    for var in ("POLYMARKET_KEY_ID", "POLYMARKET_SECRET_KEY"):
        if not os.environ.get(var):
            sys.exit(f"Missing {var} in .env")
    client = PolymarketUS(
        key_id=os.environ["POLYMARKET_KEY_ID"],
        secret_key=os.environ["POLYMARKET_SECRET_KEY"],
    )

    rows, _ = pm_core.parse_positions(client.portfolio.positions())
    if not rows:
        print("No open positions.")
        cancel_flow(client)
        return

    print("\nYour positions:")
    for i, r in enumerate(rows):
        print(f"  [{i}] {r['bet']:<22} {r['market']:<34} "
              f"{r['shares']:>8.2f} sh  value ${r['value']:>8.2f}  mark {r['mark']:.3f}")

    pick = ask("\nPick position #  (or 'c' to cancel open orders): ")
    if pick.lower() == "c":
        cancel_flow(client); return
    try:
        r = rows[int(pick)]
    except (ValueError, IndexError):
        print("Invalid selection."); return

    is_long = r["net"] > 0
    slug = r["slug"]
    your_mark = r["mark"]
    long_cur = round(your_mark if is_long else 1 - your_mark, 4)

    print(f"\nSelected: {r['bet']}  ({'long/first' if is_long else 'short/second'} side)")
    print("Actions:  [1] Buy $ (fill now)   [2] Cash out full   [3] Sell part (fill now)")
    act = ask("Action #: ")

    if act == "2":
        print(f"\nWill MARKET-CLOSE all {r['shares']:.2f} sh of {r['bet']} (~{fmt(r['value'])}).")
        if not confirm("Close now?"):
            print("Cancelled."); return
        res = client.orders.close_position({"marketSlug": slug, "slippageTolerance": slip(long_cur)})
        print("\nRESULT:\n", res)
        client.close()
        return

    if act == "1":
        dollars = float(ask("Buy how many $ of this outcome? $"))
        intent = "ORDER_INTENT_BUY_LONG" if is_long else "ORDER_INTENT_BUY_SHORT"
        params = {
            "marketSlug": slug, "intent": intent, "type": "ORDER_TYPE_MARKET",
            "slippageTolerance": slip(long_cur),
            "cashOrderQty": {"value": f"{dollars:.2f}", "currency": "USD"},
            "tif": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL",
        }
        label = f"BUY  ~{fmt(dollars)} of {r['bet']}"
    elif act == "3":
        qty = min(float(ask(f"Sell how many shares (max {r['shares']:.2f})? ")), r["shares"])
        intent = "ORDER_INTENT_SELL_LONG" if is_long else "ORDER_INTENT_SELL_SHORT"
        params = {
            "marketSlug": slug, "intent": intent, "type": "ORDER_TYPE_MARKET",
            "slippageTolerance": slip(long_cur),
            "quantity": float(qty),
            "tif": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL",
        }
        label = f"SELL  {qty:g} sh of {r['bet']}"
    else:
        print("Unknown action."); return

    preview_and_submit(client, params, is_long, label)


if __name__ == "__main__":
    main()
