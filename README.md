# polymarket-research

Live trading and monitoring system for Polymarket US event contracts —
multi-process Python, Supabase as shared state, Streamlit dashboard.

## What this is

A personal, single-account tool for trading and watching **Polymarket US**
(the CFTC-regulated US venue) sports/event contracts. It runs three cooperating
processes: a **logger** that polls the account and writes snapshots to Supabase,
a read-only **Streamlit dashboard** that renders live positions, PnL, and an
equity curve from those snapshots, and a guarded **order CLI** for dollar-amount
buys, cash-outs, and cancels. It is functional and live-tested for buys/monitoring;
treat it as a personal utility, not production or audited software.

## Architecture

The design is driven by one hard constraint: the `polymarket-us` SDK's order and
native (gRPC) code path **segfaults when run inside Streamlit's event loop**. So
every SDK call is quarantined to a standalone process, and the dashboard is a pure
Supabase reader that touches no native code and cannot crash from it. Supabase is
the shared state between processes.

```mermaid
flowchart LR
    API["Polymarket US API<br/>(REST + gRPC)"]
    SB[("Supabase<br/>portfolio_snapshots")]
    LOG["logger.py<br/>(always on)"]
    APP["app.py<br/>Streamlit dashboard"]
    TRADE["trade.py<br/>(on demand)"]
    CORE["pm_core.py<br/>shared parsing + PnL"]

    LOG -->|"poll positions,<br/>balances, bid/ask"| API
    LOG -->|"write snapshots"| SB
    APP -->|"read only"| SB
    TRADE -->|"preview / order / cancel"| API
    CORE -.imported by.-> LOG
    CORE -.imported by.-> TRADE
```

Key domain facts baked into the code (learned the hard way):

- **Market sides.** In a market slug the *first* team is the long/YES side (the
  only directly tradable side); the *second* is the short/NO side (synthetic). A
  position on the second outcome shows a **negative** `netPosition`. `price.value`
  in an order is *always* the long-side price regardless of which side you hold.
- **PnL.** You are economically long whichever outcome you hold, so
  `unrealized = value − cost` with no sign flip. **Portfolio value = buying_power
  (spendable) + Σ position value** — `currentBalance` includes reserved collateral
  and would double-count it.
- **Order body shapes.** `preview` wraps the order under `{"request": {...}}`;
  `create` and `close_position` take it flat. A market **buy** is a dollar amount
  (`cashOrderQty`); a market **sell** is a share count (`quantity`).

## Repo layout

| File | Role |
|---|---|
| `pm_core.py` | Shared, UI-free parsing and PnL math. Single source of truth: `parse_positions`, `parse_balances`, bid/ask enrichment. Imported by `logger.py` and `trade.py`. |
| `logger.py` | Always-on process. Polls positions/balances/bid-ask via the SDK and writes a snapshot to Supabase every `LOGGER_INTERVAL` seconds. The only always-on SDK consumer. |
| `app.py` | Streamlit dashboard. Reads **only** Supabase — metrics with tick flashing, positions grouped by game with logos and bid/ask, margin bar, equity curve, and a data-freshness indicator. Makes no SDK calls. |
| `trade.py` | On-demand order CLI in its own process. Dollar-amount market buys, full cash-out (`close_position`), partial sells, and cancel/view open orders — each with a preview → typed-CONFIRM gate and post-submit fill polling. |
| `supabase_setup.sql` | Table schema, index, and RLS enablement for `portfolio_snapshots`. |
| `requirements.txt` | `polymarket-us`, `streamlit`, `pandas`, `python-dotenv`, `supabase`. |
| `.env.example` | Template for API keys, Supabase URL/key, and logger interval. |
| `.streamlit/config.toml` | Dashboard theme. |
| `.gitignore` | Excludes `.env`, `.venv/`, caches. **Keep `.env` out of git.** |

## Running it

Requires Python 3.10+ and a (dedicated) Supabase project.

```bash
# 1. environment
python3 -m venv .venv && source .venv/bin/activate   # or: uv venv && source .venv/bin/activate
pip install -r requirements.txt                       # or: uv pip install -r requirements.txt

# 2. Supabase: run supabase_setup.sql once in the SQL editor to create the table

# 3. credentials
cp .env.example .env       # then fill in your keys (never commit this file)
```

Polymarket keys come from `polymarket.us/developer`; the Supabase URL and
**service_role** key come from Project Settings → API. The service_role key is
used by the logger to insert and bypasses RLS — keep it private.

## Start-up command sequence checklist

Two always-on terminals, plus a third only when trading:

```bash
# Terminal 1 — logger (writes snapshots to Supabase)
cd ~/polymarket-research && source .venv/bin/activate && python logger.py

# Terminal 2 — dashboard (reads Supabase)
cd ~/polymarket-research && source .venv/bin/activate && streamlit run app.py

# Terminal 3 — only when placing an order
cd ~/polymarket-research && source .venv/bin/activate && python trade.py
```

The dashboard's freshness dot (🟢/🔴) reflects whether the logger is writing. If
it goes red, restart Terminal 1 only — the dashboard keeps running.

## Limitations

- **Single account, personal use.** No multi-user, no auth, no test suite. Real
  money; every order is live.
- **SDK native instability.** The whole multi-process design exists because the
  SDK segfaults under Streamlit. If a future SDK version changes internals, the
  isolation assumptions may need revisiting.
- **Dashboard freshness = logger cadence.** The UI is only as current as the last
  snapshot (`LOGGER_INTERVAL`, default 20s). Lower it for livelier updates at the
  cost of Supabase storage.
- **No auto-recovery.** If `logger.py` dies it must be restarted by hand (the
  freshness dot surfaces this). If Supabase is unreachable, the dashboard shows
  stale/empty data.
- **Market-structure assumptions.** Side/price logic assumes the first-team =
  long/YES convention and two-outcome (plus over/under) sports markets. Untested
  on other market types; verify the exchange preview before trusting any order.
- **Preview ≠ fill simulation.** `orders.preview` validates and echoes the order;
  it does not simulate matching. Market IOC orders fill or cancel asynchronously.
- **Rate limits.** The logger's per-cycle calls scale with open positions; a very
  large book plus a short interval could approach API limits.
- **Small sample.** Verified across a handful of live orders and sessions, not a
  long production run. Treat unverified paths (partial sells, cancels, unusual
  market types) with a small test first.