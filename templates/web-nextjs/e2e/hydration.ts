import { expect, type Page } from "@playwright/test";

/**
 * Opens `path` and waits until React has hydrated the page (the root layout's HydrationMarker sets `data-hydrated`
 * on <html> in an effect). Use it before filling or clicking anything: on a cold instance an input before hydration
 * goes to the server-rendered HTML, so a form does a native submit and its client handler never runs (#1445).
 */
export async function gotoHydrated(page: Page, path = "/") {
  const response = await page.goto(path);
  await expect(page.locator("html")).toHaveAttribute("data-hydrated", "true", { timeout: 15_000 });
  return response;
}
