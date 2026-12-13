"use client";

import { useEffect } from "react";

/**
 * Sets `data-hydrated` on <html> once React has hydrated the page. Before that, a click on a form does a native
 * submit that bypasses its client handler, so e2e and smoke tests wait for the marker (`gotoHydrated` in e2e/) before
 * any input (#1445). It renders nothing.
 */
export function HydrationMarker() {
  useEffect(() => {
    document.documentElement.dataset.hydrated = "true";
  }, []);
  return null;
}
