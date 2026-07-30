"""
pm_core — shared Polymarket US parsing (no Streamlit, no UI).

Single source of truth so the logger (logger.py) and order CLI (trade.py)
agree on parsing and PnL. Key rule: you are LONG the outcome you hold
regardless of net sign, so uPnL = value - cost (no sign flip).
"""


def as_dict(x):
    if isinstance(x, dict):
        return x
    for attr in ("model_dump", "dict", "to_dict"):
        f = getattr(x, attr, None)
        if callable(f):
            try:
                return f()
            except Exception:
                pass
    return getattr(x, "__dict__", {}) or {}


def money(x, default=0.0):
    if isinstance(x, dict):
        x = x.get("value", x.get("amount", x.get("price")))
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def parse_positions(resp):
    """Return (rows, totals). uPnL = value - cost (no sign flip)."""
    tot = {"unrealized": 0.0, "realized": 0.0, "value": 0.0}
    if resp is None:
        return [], tot
    d = as_dict(resp)
    pos = d.get("positions", d)
    items = list(pos.values()) if isinstance(pos, dict) else (pos if isinstance(pos, list) else [])
    out = []
    for it in items:
        p = as_dict(it)
        net = money(p.get("netPositionDecimal", p.get("netPosition")))
        tot["realized"] += money(p.get("realized"))
        if abs(net) < 1e-9:
            continue
        cost = money(p.get("cost"))
        value = money(p.get("cashValue"))
        md = as_dict(p.get("marketMetadata"))
        team = md.get("team") if isinstance(md.get("team"), dict) else {}
        out.append({
            "slug": md.get("slug", ""),
            "eventId": md.get("eventId") or md.get("eventSlug") or md.get("title", ""),
            "logo": team.get("logo", ""),
            "market": md.get("title", md.get("slug", "—")),
            "bet": md.get("outcome", "—"),
            "shares": abs(net),
            "net": net,
            "avg": money(p.get("avgPx")),
            "mark": value / abs(net) if net else 0.0,
            "cost": cost,
            "value": value,
            "upnl": value - cost,
        })
        tot["unrealized"] += (value - cost)
        tot["value"] += value
    return out, tot


def parse_balances(resp):
    if resp is None:
        return {"cash": 0.0, "buying_power": 0.0, "margin": 0.0}
    d = as_dict(resp)
    lst = d.get("balances", [])
    b = as_dict(lst[0]) if lst else {}
    return {
        "cash": money(b.get("currentBalance")),
        "buying_power": money(b.get("buyingPower")),
        "margin": money(b.get("marginRequirement")),
    }


def bbo_quotes(bbo):
    """best bid / ask / current price; the real payload nests under 'marketData'."""
    md = as_dict(as_dict(bbo).get("marketData", bbo))
    return money(md.get("bestBid")), money(md.get("bestAsk")), money(md.get("currentPx"))


def enrich_with_bbo(rows, bbo_getter):
    """Add bid/ask/spread/exit to each row using bbo_getter(slug). Quotes are
    flipped to the outcome actually held (the non-reference / short side)."""
    for r in rows:
        bid = ask = None
        try:
            b, a, cur = bbo_quotes(bbo_getter(r.get("slug")))
            mark = r.get("mark", 0.0)
            if cur and a and b and abs(mark - cur) > abs(mark - (1 - cur)):
                b, a = (1 - a), (1 - b)
            bid, ask = (b or None), (a or None)
        except Exception:
            pass
        r["bid"] = bid
        r["ask"] = ask
        r["spread"] = (ask - bid) if (bid and ask) else None
        r["exit"] = (r.get("shares", 0.0) * bid) if bid else r.get("value", 0.0)
    return rows