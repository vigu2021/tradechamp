import { generalErrorMessage } from "@/lib/api/error-messages";
import { ApiError } from "@/lib/api/errors";

/** What to tell the admin about a list that didn't load, or a coin that wasn't added or removed. */
export function watchlistErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return generalErrorMessage(error);
  }

  switch (error.code) {
    case "symbol_not_trading":
      return "This coin isn't available on Binance right now.";
    case "exchange_unavailable":
      return binanceUnavailableMessage(error.retryAfterSeconds);
    default:
      return generalErrorMessage(error);
  }
}

function binanceUnavailableMessage(retryAfterSeconds: number | null): string {
  return retryAfterSeconds === null
    ? "Can't reach Binance right now."
    : `Binance asks us to slow down. Try again in ${retryAfterSeconds} seconds.`;
}
