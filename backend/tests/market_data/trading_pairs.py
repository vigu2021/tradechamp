from app.market_data.types import TradingPair


def usdt_pair(base_asset: str) -> TradingPair:
    return TradingPair(symbol=f"{base_asset}USDT", base_asset=base_asset, quote_asset="USDT")
