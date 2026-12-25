import { useEffect, useState } from "react";
import { languages, reasons, statuses } from "./api";

/** What the desk shows. All of it is in the address, except the search text. */
export type Route = {
  tab: "inbox" | "queue" | "metrics";
  view: string;
  status: string;
  reason: string;
  language: string;
  brand: string;
  page: number;
  // The desk's own reference. Never the id that opens the customer's chat.
  open: string;
  // Which shipments the metrics count. Days are in India.
  period: string;
  from: string;
  to: string;
};
export const start: Route = {
  tab: "inbox",
  view: "",
  status: "",
  reason: "",
  language: "",
  brand: "",
  page: 1,
  open: "",
  period: "",
  from: "",
  to: "",
};
const date = (v: string) =>
  /^20\d\d-\d\d-\d\d$/.test(v) && !isNaN(Date.parse(v));
const known: Record<string, (value: string) => boolean> = {
  tab: (v) => v === "queue" || v === "metrics",
  view: (v) => v === "attention" || v === "mine",
  status: (v) => Object.hasOwn(statuses, v),
  reason: (v) => Object.hasOwn(reasons, v),
  language: (v) => Object.hasOwn(languages, v),
  brand: (v) => v.length <= 100,
  period: (v) => ["today", "week", "month", "dates"].includes(v),
  from: date,
  to: date,
  page: (v) => /^[1-9]\d{0,5}$/.test(v),
  open: (v) => /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(v),
};
/** Anything the desk does not know is ignored, so an old or edited link still opens. */
function read(): Route {
  const found: Record<string, string | number> = { ...start };
  for (const [key, value] of new URLSearchParams(location.search))
    if (value && known[key]?.(value))
      found[key] = key === "page" ? Number(value) : value;
  return found as Route;
}
function address(route: Route) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(route))
    if (value !== start[key as keyof Route]) query.set(key, String(value));
  return location.pathname + (query.size ? "?" + query : "");
}

export function useRoute() {
  const [route, set] = useState(read);
  useEffect(() => {
    const moved = () => set(read());
    addEventListener("popstate", moved);
    return () => removeEventListener("popstate", moved);
  }, []);
  /** Each step can be undone with Back. `replace` corrects the current step instead. */
  function go(change: Partial<Route>, replace = false) {
    const next = { ...route, ...change };
    if (address(next) === address(route)) return;
    // Going from case to case is one step, so Back always returns to the list.
    const swap = replace || (!!route.open && !!next.open);
    const opened = swap
      ? !!history.state?.opened
      : !!next.open && route.tab === "inbox";
    history[swap ? "replaceState" : "pushState"]({ opened }, "", address(next));
    set(next);
  }
  /** Return to the list. Undo the step if the list opened the case, so Back does not
   * open it again. A case opened from a link or the queue has no list to go back to. */
  function close() {
    if (history.state?.opened) history.back();
    else go({ open: "" }, true);
  }
  return { route, go, close };
}

/** Customers can be found by what is typed here, so it stays out of the history. */
const key = "ops-search";
export const savedSearch = () => sessionStorage.getItem(key) ?? "";
export const saveSearch = (text: string) =>
  text ? sessionStorage.setItem(key, text) : sessionStorage.removeItem(key);
