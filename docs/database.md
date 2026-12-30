# Data storage

- **Postgres 18**: permanent data. Tables are added here as each feature is built.
- **Valkey** (Redis-compatible): short-lived data with automatic expiry. AOF persistence is on, so data survives restarts.

## Postgres

```mermaid
erDiagram
    users {
        bigint id PK
        text email UK "lowercased"
        text password_hash "argon2, salt inside"
        varchar role "admin | viewer"
        timestamptz created_at
    }
    instruments ||--o{ candles : has
    instruments {
        bigint id PK
        text symbol "BTCUSDT, trimmed and uppercase, unique with market"
        text base_asset "BTC, as Binance splits the symbol"
        text quote_asset "USDT, what the price is in"
        varchar market "spot | perp"
        boolean is_active "false once removed from the watchlist"
        boolean is_ready "it has caught up since it was added, so the chart may show it"
        varchar load_problem "not_trading | failed, or null when its last update worked"
        timestamptz created_at
    }
    candles {
        bigint instrument_id PK, FK
        timestamptz open_time PK "a whole minute"
        numeric open
        numeric high
        numeric low
        numeric close
        numeric volume "in the coin, not in USDT"
    }
```

An instrument is one thing you can trade, such as BTCUSDT on spot; its market is only the spot or perp part. It is never deleted, only made inactive, so its candles stay.

`candles` holds finished 1-minute candles only. Larger timeframes are built from them when read, and start on UTC boundaries. A missing minute has no row.

## Valkey keys

| Key | Type | Value | Expires |
|---|---|---|---|
| `session:<token_hash>` | hash | `user_id`, `created_at` | 7 days |
| `user:<user_id>:sessions` | sorted set | the user's `token_hash`es, each scored by its expiry time in milliseconds, the same moment the session expires; expired entries pruned on every login, then the oldest logged out past 20 | as long as its longest session |
| `login_attempts:ip:<ip>` | counter | recent login attempts from that IP | 15 minutes after the first attempt |
| `login_attempts:email_and_ip:<email_hash>:<ip>` | counter | recent login attempts for that email from that IP (not counted if any counter refused the attempt; cleared on success) | 15 minutes after the first attempt |
| `login_attempts:email:<email_hash>` | counter | recent login attempts for that email from all IPs (not counted if any counter refused the attempt) | 15 minutes after the first attempt |
| `signup_attempts:ip:<ip>` | counter | signup attempts from that IP, successful or not (counted before the password is hashed) | 1 hour after the first attempt |
| `candle_worker:heartbeat` | string | `1`; without it, the candle worker isn't running | 2 minutes after the worker last renewed it, which it does every minute |
| `candle_worker:added_instruments` | list | IDs of instruments just added, which the worker takes to load them at once | 2 minutes after the last one was added |

`<token_hash>` is the SHA-256 of the cookie token: the raw token is never stored.

`<email_hash>` is the SHA-256 of the lowercased email, so key names never show who tried to log in. It isn't a secret: anyone holding a copy of Valkey can still check whether a guessed email is in it.

Login counters count an attempt before its password is checked; a counter already at its limit refuses without counting. A login that succeeds, or whose password couldn't be checked (a 503), takes its attempt back, only from windows it was counted in.

In rate-limit keys, `<ip>` is the client's IPv4 address, or for IPv6 its /64 network (`2001:db8:1:2::/64`), the usual unit a provider assigns, within which addresses can be rotated freely. Devices sharing a /64 share its limits, like devices behind one IPv4 address.

Multi-step logic that reads and then writes runs as Lua scripts (`app/<feature>/lua/*.lua`), so nothing can run in between. The exception is ending a session: it reads the user, then deletes, and only the request whose delete removed the session reports the logout.

## Conventions

- Postgres primary keys: `bigint` identity (`GENERATED ALWAYS AS IDENTITY`). Except `candles`: an instrument and a minute already identify a row, and an extra id would need a second index on the largest table.
- IDs are guessable, so rows owned by a user are only loaded through their owner (filter by `id` and `user_id`); another user's ID is "not found".
- Timestamps: `timestamptz`, always UTC.
- Fixed-choice columns (`role`, `status`, ...): `varchar` without a length + `CHECK` constraint, not Postgres enum types. A `StrEnum` in the model gives both.
- Money and prices: `numeric`, never floating point.
- Table names: plural, snake_case. Valkey keys: lowercase, colon-separated. `noun:<id>`, plus `:detail` for something that belongs to it; a counter is `noun:<what it counts by>:<id>`.
- Every Valkey key has an expiry: nothing lives there forever.
