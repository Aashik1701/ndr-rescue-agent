import { useEffect, useState, useRef } from "react";
export const base = "/api/ops/conversations";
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
  HUMAN: "On desk",
};
export type Shipment = {
  id: string;
  awb: string;
  brand: string;
  reason: string;
  language: string;
  status: string;
  opening_id?: number;
  receipt_id?: number;
  receipt_delivered?: boolean;
  remote_opt_out?: "pending" | "confirmed" | "rejected" | null;
  updated: string;
};
export type Message = { id: number; role: string; text: string; at: string };
export type Detail = Shipment & { events: Message[]; outcome?: string };
export function logout() {
  sessionStorage.removeItem("ops");
  location.replace("/ops");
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
    throw new Error(
      "Connection interrupted. Check your network and try again.",
    );
  });
  if (res.status === 401 && sessionStorage.getItem("ops")) logout();
  if (!res.ok)
    throw new Error(
      (await res.json().catch(() => null))?.detail || "Service unavailable",
    );
  return res.json();
}
export function useFeed<T>(url: string, token?: string) {
  const [data, set] = useState<T>();
  const [loaded, loadedUrl] = useState("");
  const revision = useRef(0);
  const [error, fail] = useState("");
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
        }
      } catch (e) {
        if (!ctl.signal.aborted)
          fail(e instanceof Error ? e.message : "Connection lost");
      }
      if (!ctl.signal.aborted) timer = window.setTimeout(poll, 4000);
    }
    void poll();
    return () => {
      ctl.abort();
      clearTimeout(timer);
    };
  }, [url, token, version]);
  function reload(next?: T) {
    revision.current++;
    if (next) set(next);
    refresh((v) => v + 1);
  }
  return { data, error, refresh: reload, loading: loaded !== url };
}
export const time = (at: string) =>
  new Date(at).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
  });
