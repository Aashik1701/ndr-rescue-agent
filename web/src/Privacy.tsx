import { useEffect, useState } from "react";
import { request, type Detail } from "./api";

/** Shown details are hidden again after this long, in case the screen is left open. */
const minutes = 5;

/** The server hides personal details. A lead can fetch one unmasked copy, which is
 * recorded. It lives only here, so leaving the case or a refresh hides it again. */
export function useDetails(
  masked: Detail | undefined,
  url: string,
  token?: string,
) {
  const [full, keep] = useState<Detail>();
  const [busy, wait] = useState(false);
  const [failure, fail] = useState("");
  useEffect(() => {
    if (!full) return;
    const timer = setTimeout(() => keep(undefined), minutes * 60000);
    return () => clearTimeout(timer);
  }, [full]);
  async function show() {
    wait(true);
    fail("");
    try {
      keep(await request<Detail>(url + "/reveal", token, {}));
    } catch (e) {
      fail(e instanceof Error ? e.message : "The request failed.");
    } finally {
      wait(false);
    }
  }
  const text = new Map(full?.events.map((e) => [e.id, e.text]));
  const shown = masked &&
    full && {
      ...masked,
      id: full.id,
      awb: full.awb,
      events: masked.events.map((e) => ({
        ...e,
        text: text.get(e.id) ?? e.text,
      })),
    };
  // Messages that came after the copy are still masked.
  const newest = full?.events.at(-1)?.id ?? 0;
  const newer = masked?.events.some(
    (e) => e.id > newest && ["customer", "agent", "desk"].includes(e.role),
  );
  return {
    shown: shown || masked,
    open: !!full,
    newer: !!full && !!newer,
    busy,
    failure,
    show,
    hide: () => keep(undefined),
  };
}

export function Privacy({
  details: d,
  lead,
}: {
  details: ReturnType<typeof useDetails>;
  lead: boolean;
}) {
  return (
    <div className="privacy" role="group" aria-label="Personal details">
      <span role="status">
        {d.failure ||
          (d.open
            ? `Personal details are showing for ${minutes} minutes. This was recorded.`
            : "Phone numbers, addresses and order numbers are hidden." +
              (lead ? "" : " A lead can show them."))}
      </span>
      {/* One button for both, so keyboard focus stays on it. */}
      {lead && (
        <button
          aria-disabled={d.busy}
          onClick={() => d.busy || (d.open ? d.hide() : void d.show())}
        >
          {d.open ? "Hide" : "Show details"}
        </button>
      )}
      {d.open && d.newer && (
        <button
          aria-disabled={d.busy}
          onClick={() => d.busy || void d.show()}
        >
          Show new messages
        </button>
      )}
    </div>
  );
}
