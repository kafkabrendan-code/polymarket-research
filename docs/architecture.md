# Architecture

## Why it's shaped this way

The `polymarket-us` SDK's order / native (gRPC) code path **segfaults when run
inside Streamlit's event loop**. Every attempt to call the SDK from the dashboard
eventually took the process down. So the design quarantines *all* SDK access into
standalone processes, and the dashboard is a **pure Supabase reader** that imports
no SDK and makes no native calls — it therefore cannot crash from that path.
Supabase is the shared state between the processes.

## Component map

```mermaid
flowchart LR
    PM[("Polymarket US API<br/>REST")]
    SB[("Supabase / Postgres<br/>portfolio_snapshots")]

    subgraph manual["Started independently, per terminal"]
        LOG["Snapshot logger<br/><i>python logger.py</i><br/>SDK read · 20s timer"]
        APP["Dashboard<br/><i>streamlit run app.py</i><br/>Supabase read-only"]
        TR["Order CLI<br/><i>python trade.py</i><br/>SDK · places orders"]
    end

    CORE(["pm_core.py<br/>shared parsing + PnL"])

    LOG -->|"positions · balances · bbo"| PM
    LOG -->|"insert snapshot"| SB
    SB -->|"latest snapshot + history"| APP
    TR <-->|"preview → CONFIRM → create / close / cancel"| PM

    CORE -.imported by.-> LOG
    CORE -.imported by.-> TR
```

Note: `app.py` does **not** touch the Polymarket API or import `pm_core` — it only
reads Supabase. Only `logger.py` and `trade.py` use the SDK, each in its own
process so a native crash is contained.

## Data flow

1. **logger.py** (always on) polls `positions()`, `balances()`, and `markets.bbo()`
   per open position, computes derived fields via `pm_core` (uPnL, portfolio value,
   bid/ask/exit, game grouping), and inserts one `portfolio_snapshots` row every
   `LOGGER_INTERVAL` seconds.
2. **app.py** reads the latest snapshot each refresh for the live view, and a time
   window of snapshots for the equity chart. Its freshness dot reflects the age of
   the newest snapshot, i.e. whether the logger is alive.
3. **trade.py** (on demand) is the only writer to the exchange: it previews an
   order, requires a typed CONFIRM, submits, and polls the order for its fill state.

## Shared PnL conventions (in `pm_core.py`)

- You are economically **long the outcome you hold**, regardless of the sign of
  `netPosition`, so `uPnL = value − cost` (no sign flip).
- **Portfolio value = buying_power (spendable) + Σ position value.** `currentBalance`
  includes collateral reserved for positions and must not be added on top.
- In a market slug the first team is the long/YES (tradable) side and the second is
  the short/NO (synthetic) side; order `price.value` is always the long-side price.

## Failure modes

- **logger dies** → snapshots stop; the dashboard's dot turns 🔴 and data goes stale.
  Restart `logger.py` only; the dashboard keeps running.
- **Supabase unreachable** → dashboard shows stale/empty data; logger prints errors
  and retries on the next tick.
- **SDK/native crash** → can only occur in `logger.py` or `trade.py` (their own
  processes), never in the dashboard.