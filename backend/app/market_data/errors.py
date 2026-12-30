from app.core.errors.codes import ErrorCode


class MarketDataError(ErrorCode):
    INSTRUMENT_NOT_FOUND = ("instrument_not_found", 404, "We don't follow this instrument.")
    SYMBOL_NOT_FOUND = ("symbol_not_found", 404, "Binance has no such symbol on this market.")
    SYMBOL_NOT_TRADING = ("symbol_not_trading", 409, "This symbol isn't trading on Binance right now.")
    EXCHANGE_UNAVAILABLE = ("exchange_unavailable", 503, "Couldn't get an answer from Binance. Try again later.")
