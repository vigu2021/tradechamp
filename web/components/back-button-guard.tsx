"use client";

import { type ReactNode, useEffect, useRef } from "react";

/**
 * Keeps private content from coming back with the Back button after a logout. A browser can bring back a page
 * from memory, exactly as it was left, without asking the server. So the content is hidden when the page is left,
 * and a page brought back this way is reloaded, which checks the login again.
 */
export function BackButtonGuard({ children }: { children: ReactNode }) {
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function hideContent() {
      if (contentRef.current) {
        contentRef.current.hidden = true;
      }
    }

    function reloadIfFromMemory(event: PageTransitionEvent) {
      if (event.persisted) {
        window.location.reload();
      }
    }

    window.addEventListener("pagehide", hideContent);
    window.addEventListener("pageshow", reloadIfFromMemory);
    return () => {
      window.removeEventListener("pagehide", hideContent);
      window.removeEventListener("pageshow", reloadIfFromMemory);
    };
  }, []);

  return <div ref={contentRef}>{children}</div>;
}
