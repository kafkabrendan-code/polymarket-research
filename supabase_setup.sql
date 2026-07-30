-- Run once in the Supabase SQL editor (SQL Editor -> New query).
-- Use a DEDICATED Supabase project for this; the logger writes with the
-- service_role key, which bypasses RLS.

create table if not exists portfolio_snapshots (
    id              bigint generated always as identity primary key,
    ts              timestamptz not null default now(),
    portfolio_value numeric,   -- buying_power + sum(position value)
    cash            numeric,    -- currentBalance (free + reserved)
    buying_power    numeric,    -- spendable cash
    margin          numeric,    -- collateral reserved for positions
    unrealized_pnl  numeric,
    realized_pnl    numeric,    -- realized on currently-open positions only
    open_positions  int,
    positions       jsonb       -- enriched rows: bet, shares, avg, mark, bid, ask, value, upnl, logo, eventId
);

create index if not exists idx_portfolio_snapshots_ts
    on portfolio_snapshots (ts desc);

-- Lock the table down: enable RLS with no public policies so the anon key
-- cannot read/write. The service_role key (used by logger.py) bypasses RLS,
-- so inserts still work.
alter table portfolio_snapshots enable row level security;

-- Optional retention: prune old rows periodically.
-- delete from portfolio_snapshots where ts < now() - interval '30 days';