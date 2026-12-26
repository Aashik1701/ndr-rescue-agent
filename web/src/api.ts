import { useEffect, useState, useRef } from "react";
export const ops = "/api/ops";
export const base = ops + "/conversations";
export type Operator = { name: string; role: "viewer" | "agent" | "lead" };
export const actions: Record<string, string> = {
  reattempt: "Book re-attempt",
  address: "Change address",
  "payment-mode": "Switch to prepaid",
  rto: "Return to sender",
  "opt-out": "Record opt-out",
};
export function age(seconds: number | null) {
  if (seconds === null) return "—";
  if (seconds < 90) return Math.max(0, Math.round(seconds)) + "s";
  if (seconds < 5400) return Math.round(seconds / 60) + "m";
  if (seconds < 172800) return Math.round(seconds / 3600) + "h";
  return Math.round(seconds / 86400) + "d";
}
export const languages: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  hinglish: "Hinglish",
  ta: "Tamil",
};
export const reasons: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Unreachable",
  FUTURE_DELIVERY_REQUESTED: "Future delivery",
  ADDRESS_ISSUE: "Address issue",
  COD_NOT_READY: "COD not ready",
  CUSTOMER_REFUSED: "Refused",
};
export const statuses: Record<string, string> = {
  AWAITING_INTENT: "Awaiting reply",
  AWAITING_DATE_SLOT: "Awaiting slot",
  AWAITING_ADDRESS: "Awaiting address",
  AWAITING_PINCODE: "Awaiting PIN",
  AWAITING_CONFIRM: "Confirming",
  EXECUTING: "Processing",
  RESOLVED: "Resolved",
  CLOSED: "Closed",
  OPTED_OUT: "Opted out",
  OPT_OUT_REJECTED: "TMS opt-out rejected",
  HANDOFF: "Needs help",
  NO_REPLY: "No reply",
  NOT_CONTACTED: "Not contacted yet",
  HUMAN: "On desk",
};
/** Why a case is at the top of the list. */
export const urgent = {
  stop_rejected: "Opt-out not accepted",
  waiting: "Waiting",
  unanswered: "Waiting",
  stuck: "Update delayed",
  no_reply: "No reply",
};
export type Shipment = {
  id: string;
  // Opens the case on the desk only. Safe to keep in the address.
  ref: string;
  awb: string;
  brand: string;
  reason: string;
  language: string;
  status: string;
  // What the desk shows. A silent customer is not one who needs help.
  stage?: string;
  opening_id?: number;
  receipt_id?: number;
  receipt_delivered?: boolean;
  remote_opt_out?: "pending" | "confirmed" | "rejected" | null;
  updated: string;
  attempted_at?: string | null;
  delivered?: string | null;
  owner?: string | null;
  // Only in the list.
  attention?: keyof typeof urgent | null;
  waiting_seconds?: number | null;
  purged?: string | null;
};
export type Message = {
  id: number;
  role: string;
  text: string;
  at: string;
  actor?: string | null;
  // Only on the desk's own replies.
  submission?: string | null;
};
/** One change we asked the TMS to make. */
export type Change = {
  action: string;
  state:
    | "queued"
    | "retrying"
    | "uncertain"
    | "blocked"
    | "failed"
    | "confirmed"
    | "cancelled";
  created: string;
  sent_at: string | null;
  error: string | null;
  checked_at: string | null;
  finding: string | null;
  reviewed_at: string | null;
  reviewed_by: string | null;
  date: string | null;
  slot: string | null;
};
export type Detail = Shipment & {
  events: Message[];
  // Only on the desk.
  changes?: Change[];
  outcome?: string;
  // Only on the customer's screen.
  cleared?: boolean;
  // Made for a visitor in a test company of its own, so the desk never lists it.
  demo?: boolean;
  languages?: string[];
  can?: string[];
  proposal?: { action: string; date: string | null; slot: string | null };
  options?: {
    date: string;
    text: string;
    slots: { id: string; text: string }[];
  }[];
};
/** Set when the service ended the session, so the sign-in page can say so. */
export const ended = "ops-ended";
/** The address and any unsent reply stay, so signing in again continues the work. */
function expire() {
  sessionStorage.removeItem("ops");
  sessionStorage.removeItem("ops-search");
  sessionStorage.setItem(ended, "1");
  location.reload();
}
/** `status` is 0 when the service was never reached. */
export class Failure extends Error {
  constructor(
    message: string,
    readonly status = 0,
  ) {
    super(message);
  }
}
export async function request<T>(
  url: string,
  token?: string,
  body?: object,
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch(url, {
    signal: signal ?? AbortSignal.timeout(60000),
    method: body ? "POST" : "GET",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: JSON.stringify(body),
  }).catch(() => {
    throw new Failure(
      "Connection interrupted. Check your network and try again.",
    );
  });
  if (res.status === 401 && sessionStorage.getItem("ops")) expire();
  if (!res.ok)
    throw new Failure(
      (await res.json().catch(() => null))?.detail || "Service unavailable",
      res.status,
    );
  return res.json();
}
export function useFeed<T>(url: string, token?: string, every = 4000) {
  const [data, set] = useState<T>();
  const [loaded, loadedUrl] = useState("");
  const revision = useRef(0);
  const [error, fail] = useState("");
  const [missing, lose] = useState(false);
  const [version, refresh] = useState(0);
  useEffect(() => {
    const ctl = new AbortController();
    let timer: number;
    async function poll() {
      const current = revision.current;
      try {
        const next = await request<T>(
          url,
          token,
          undefined,
          AbortSignal.any([ctl.signal, AbortSignal.timeout(10000)]),
        );
        if (!ctl.signal.aborted && current === revision.current) {
          loadedUrl(url);
          set(next);
          fail("");
          lose(false);
        }
      } catch (e) {
        if (ctl.signal.aborted) return;
        fail(e instanceof Error ? e.message : "Connection lost");
        // Asking again cannot help: the address itself is wrong.
        if (e instanceof Failure && e.status === 404) {
          lose(true);
          return;
        }
      }
      if (!ctl.signal.aborted) timer = window.setTimeout(poll, every);
    }
    void poll();
    return () => {
      ctl.abort();
      clearTimeout(timer);
    };
  }, [url, token, version, every]);
  function reload(next?: T) {
    revision.current++;
    if (next) set(next);
    refresh((v) => v + 1);
  }
  return { data, error, missing, refresh: reload, loading: loaded !== url };
}
/** Shipments, slots and the desk all run on India time, wherever the screen is. */
const india = { timeZone: "Asia/Kolkata" };
export const time = (at: string, seconds = false) =>
  new Date(at).toLocaleTimeString("en-IN", {
    ...india,
    hour: "2-digit",
    minute: "2-digit",
    second: seconds ? "2-digit" : undefined,
  });
export const day = (at: string | Date, locale = "en-IN", year = true) =>
  new Date(at).toLocaleDateString(locale, {
    ...india,
    day: "numeric",
    month: "short",
    year: year ? "numeric" : undefined,
  });
/** Time today, otherwise the date. A bare time hides how old a case is. */
export const when = (at: string) =>
  day(at) === day(new Date()) ? time(at) : day(at, "en-IN", false);
