from app.core.errors.codes import AppError, ErrorCode


class MarketDataError(ErrorCode):
    SYMBOL_NOT_FOUND = ("symbol_not_found", 404, "Binance has no such symbol on this market.")
    SYMBOL_NOT_TRADING = ("symbol_not_trading", 409, "This symbol isn't trading on Binance right now.")
    EXCHANGE_UNAVAILABLE = ("exchange_unavailable", 503, "Couldn't get an answer from Binance. Try again later.")


class SymbolNotTradingError(AppError):
    """`status` is Binance's own word for why, such as `BREAK`."""

    def __init__(self, symbol: str, status: str) -> None:
        self.symbol = symbol
        self.status = status
        super().__init__(MarketDataError.SYMBOL_NOT_TRADING)
