"use client";

import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useEffect, useState } from "react";

import { LiveSocket } from "@/features/chart/engine/live/live-socket";
import { CHART_COINS_KEY } from "@/lib/coins";

/** Null before the page has opened it. */
export const LiveSocketContext = createContext<LiveSocket | null>(null);

/** Opens one websocket for the whole page, and keeps the coin list up to date with what it says. */
export function LiveSocketProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [liveSocket, setLiveSocket] = useState<LiveSocket | null>(null);

  useEffect(() => {
    const queryKey = CHART_COINS_KEY;
    const newLiveSocket = new LiveSocket({
      onCoinList: async (instruments) => {
        // The older answer of a request still running would replace this newer list.
        await queryClient.cancelQueries({ queryKey });
        queryClient.setQueryData(queryKey, instruments);
      },
      // That answer says what is wrong, such as an ended login. Cancelling a slow one each time would hide it.
      onRefused: () =>
        void queryClient.refetchQueries({ queryKey }, { cancelRefetch: false }),
    });
    setLiveSocket(newLiveSocket);
    return () => {
      newLiveSocket.close();
      setLiveSocket(null);
    };
  }, [queryClient]);

  return <LiveSocketContext value={liveSocket}>{children}</LiveSocketContext>;
}
