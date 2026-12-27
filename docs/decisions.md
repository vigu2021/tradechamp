# Decisions

What later tasks can rely on, and why. A decision explained elsewhere isn't repeated: tables and keys are in `database.md`, code structure and imports in `backend/CLAUDE.md` and `web/CLAUDE.md`. Where an old spec disagrees with these files, these files win.

Add a decision when the task that settles it is built. If one changes, edit its line: Git keeps the old one. This repo is public, so ask the owner before adding a plan that isn't built or in a GitHub issue yet.

## The product

- **Tradechamp never places orders.** Users' Binance keys, once we add them, are read-only.
- **Anyone can sign up, and only as a viewer.** An admin is made by a command on the server, so being one takes shell access there.

## Market data

- **Binance only, called directly** (#42), spot and USD-M futures. Its prices arrive as text and stay exact. All code that talks to it is in `market_data/binance/`.
- **History is 5 years of 1-minute candles**, or everything Binance has for a newer coin (#40).
- **A coin's saved candles have no gaps of our own** (#42): loading only goes forwards, from the newest saved candle. Anything that saves candles must keep this, because a minute skipped once is never looked for again. Minutes that Binance itself lacks stay missing.
- **A candle is saved 60 seconds after it ends** (#42), by Binance's clock. Binance can still change one just after its end, and a saved candle is never overwritten.
- **Only coins with the status `TRADING` load** (#42). Other coins keep the candles they have.
- **Live candles run in their own process**, separate from the API (#40, built in #45).
- **The chart asks the API for new candles** every few seconds (#40, built in #43).

## Web

- **The browser only talks to the web app,** which passes `/api/...` on to the backend (#28). The login cookie then belongs to one site, and CORS isn't needed.
