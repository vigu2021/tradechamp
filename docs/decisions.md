# Decisions

What later tasks can rely on, and why. How each part works is in the READMEs, `database.md` and the `CLAUDE.md` files; this is the short list of what was chosen. Where an old spec or issue disagrees, this list wins.

Only what is built or in a GitHub issue goes here, because this repo is public. If a decision changes, edit its line: Git keeps the old one.

## The product

- **Tradechamp never places orders.** Users' Binance keys, once we add them, are read-only.
- **Anyone can sign up, and only as a viewer.** An admin is made by a command on the server, so being one takes shell access there.

## Market data

- **Three backend folders, with imports in one direction** (#68): `chart` → `instruments` → `candles`. Code that only needs prices, such as signals, imports `candles`. On the web, what the chart and the watchlist both need about a coin is in `lib/coins.ts`.
- **Binance only, called directly** (PR #53): USD-M perpetual futures (`perp`), no dated futures. Spot was removed for now (owner, 2026-12-31), with its saved candles: adding it back takes `Market.SPOT`, its address, request spacing and own symbol filter in `binance/` (a spot symbol has no `contractType`), its name on the web, and a migration. Its prices arrive as text and stay exact.
- **A coin's first load goes back 5 years**, or to its first candle if it is newer (#40).
- **A coin's saved candles have no gaps of our own** (PR #53): loading only goes forwards, from the newest saved candle. Anything that saves candles must keep this, because a minute skipped once is never looked for again. Minutes that Binance itself lacks stay missing.
- **A candle is saved at least 60 seconds after it ends** (PR #53), by Binance's clock. Binance can still change one just after its end, and a saved candle is never overwritten.
- **Only coins with the status `TRADING` load** (PR #53). Other coins keep the candles they have.
- **A worker saves every coin's candles once a minute**, in its own process, separate from the API (#44): `tradechamp run-candle-worker`. The same process runs the price feed. Run one per database: a second repeats its requests, and sends every live price twice.
- **The worker finds new coins by reading Postgres once a minute** (#72), so an added coin starts within about a minute. There was also a message through Valkey, which only made that start sooner: not worth a second path that has to be tested too. The message that a coin changed (#78) is only for the chart.
- **The chart only gets ready coins** (#44). Ready means a coin's candles are complete up to its newest one, not that they are recent: whatever acts on prices, such as signals, must check that candle's time itself.
- **A removed coin keeps its candles** (#44). Added back, it goes on from them, and stays hidden until it has caught up.
- **The API tells the chart** (#78), over one websocket per chart page: the coin list again after every change, and at least once a minute, and the price of the one coin it follows. The list carries each coin's newest saved minute, and only a newer one makes the chart load candles. The chart never asks on a timer.
- **The price feed is the one source of live prices** (#78): one connection to Binance, which sends each coin's last 15 minutes through Valkey to every API process. Nothing live is ever saved. Only the newest price is kept for a slow browser: good for showing it, not for an alert that must see every price.
- **The web loads history in fixed blocks counted from 1970** (#43): 1000 candles, 300 for 1d. A block is final once its last minute, or a later one, is saved, and never changes after that, so the web uses it again for as long as it remembers it: until a reload, or 5 minutes after it was loaded. This leans on the two rules above: no gaps of our own, and a saved candle never changes. A live price may be drawn, but must never count as saved.
- **Times show in the viewer's local time, candles stay on UTC** (#43). Daily candles are UTC days and show only their date.

## Web

- **The browser only talks to the web app,** which passes `/api/...` on to the backend (#28). The login cookie then belongs to one site, and CORS isn't needed.
- **The live price is only for looking at** (#45): signals and backtests read saved candles, and portfolios will need a price source of their own. The chart's comes from the price feed (#78).
