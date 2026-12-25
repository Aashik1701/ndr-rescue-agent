import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import {
  actions,
  age,
  base,
  ops,
  request,
  urgent,
  useFeed,
  type Operator,
  type Shipment,
} from "./api";
import type { Route } from "./route";

type Item = {
  identity: string;
  conversation: string | null;
  awb: string;
  brand: string | null;
  action: string;
  state: "queued" | "retrying" | "uncertain" | "blocked" | "failed";
  status: string;
  attempts: number;
  error: string | null;
  created: string;
  checked_at: string | null;
  finding: string | null;
};
type Report = {
  counts: Record<Item["state"], number>;
  total: number;
  oldest_seconds: number | null;
  items: Item[];
  workers: Record<string, { seconds: number }>;
  restarts: number;
  intake: { sync: string; waiting: number };
  other_tenants_pending: number;
  alerts: string[];
  operator: Operator;
};
export const states: Record<Item["state"], [string, string]> = {
  queued: ["Queued", "Waiting for its first send."],
  retrying: [
    "Retrying",
    "The TMS has not accepted it yet. It retries by itself.",
  ],
  uncertain: ["Uncertain", "It was sent, but we do not know if it landed."],
  blocked: ["Blocked", "The stored request cannot be read. Check the key."],
  failed: ["Rejected", "It will not be sent again. Follow up by hand."],
};
const errors: Record<string, string> = {
  CONTACT_OPTED_OUT: "Customer sent STOP",
  BOOKING_UNVERIFIED: "Could not read the shipment back",
  OPT_OUT_UNVERIFIED: "Could not confirm the opt-out",
  BOOKING_CONFLICT: "The TMS shows a different booking",
  RATE_LIMIT: "TMS rate limit",
  SLOT_EXPIRED: "The slot has passed",
  TRANSPORT: "No response",
  DEADLINE: "Took too long",
  NDR_CLOSED: "The delivery failure is already closed",
};
export const reason = (code: string | null) =>
  code ? (errors[code] ?? code.toLowerCase().replaceAll("_", " ")) : "—";

function Row({
  item,
  token,
  lead,
  open,
  done,
}: {
  item: Item;
  token: string;
  lead: boolean;
  open: (id: string) => void;
  done: (next?: Report) => void;
}) {
  const [busy, wait] = useState(false);
  const [failure, fail] = useState("");
  const [note, write] = useState("");
  const [closing, close] = useState(false);
  const handled = useRef<HTMLButtonElement>(null);
  async function act(action: string) {
    if (busy) return;
    wait(true);
    fail("");
    try {
      done(
        await request<Report>(ops + "/queue/" + item.identity, token, {
          action,
          note: action === "resolve" ? note : undefined,
        }),
      );
    } catch (e) {
      done();
      fail(e instanceof Error ? e.message : "Refresh and try again.");
    } finally {
      wait(false);
    }
  }
  const [label, help] = states[item.state];
  return (
    <li>
      <div>
        <em className={"state " + item.state}>{label}</em>
        <strong>{actions[item.action] ?? item.action}</strong>
        <span>
          {item.awb}
          {item.brand && " · " + item.brand}
        </span>
        <small>
          {age((Date.now() - Date.parse(item.created)) / 1000)} old ·{" "}
          {item.attempts} {item.attempts === 1 ? "attempt" : "attempts"}
        </small>
      </div>
      <p>
        {help} {item.error && "Last result: " + reason(item.error) + "."}
      </p>
      {item.finding && (
        <p className="finding">
          Checked · {item.finding}
          {item.state === "uncertain" &&
            item.status === "rejected" &&
            item.finding.startsWith("Applied") &&
            ". The customer opted out, so ask the TMS team to cancel it."}
        </p>
      )}
      <div className="controls">
        {item.conversation && (
          <button onClick={() => open(item.conversation!)}>Open case</button>
        )}
        {lead && (
          <button aria-disabled={busy} onClick={() => act("check")}>
            Check TMS
          </button>
        )}
        {lead && item.status === "pending" && (
          <button aria-disabled={busy} onClick={() => act("retry")}>
            Retry now
          </button>
        )}
        {lead && item.status === "rejected" && !closing && (
          <button
            ref={handled}
            aria-disabled={busy}
            onClick={() => close(true)}
          >
            Mark handled
          </button>
        )}
        {busy && <small role="status">Working…</small>}
      </div>
      {closing && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void act("resolve");
          }}
        >
          <input
            autoFocus
            required
            maxLength={200}
            aria-label="What was done"
            placeholder="What was done? No phone numbers or addresses."
            value={note}
            onChange={(e) => write(e.target.value)}
          />
          <button
            className="primary"
            disabled={!note.trim()}
            aria-disabled={busy}
          >
            Save
          </button>
          <button
            type="button"
            onClick={() => {
              flushSync(() => close(false));
              handled.current?.focus();
            }}
          >
            Cancel
          </button>
        </form>
      )}
      {failure && <p role="alert">{failure}</p>}
    </li>
  );
}

type Views = { attention: number; silent: number; uncontacted: number };

/** The same cases, in the same order, as "Needs attention" in the inbox. */
function Cases({
  token,
  open,
  show,
}: {
  token: string;
  open: (id: string) => void;
  show: (filter: Partial<Route>) => void;
}) {
  const { data, error } = useFeed<{
    items: Shipment[];
    count: number;
    views: Views;
  }>(base + "?view=attention", token);
  if (!data)
    return (
      <section>
        <h2>Needs attention</h2>
        <p role="status">{error || "Loading cases…"}</p>
      </section>
    );
  const first = data.items.slice(0, 10);
  const { silent, uncontacted } = data.views;
  return (
    <section>
      <h2>Needs attention</h2>
      {first.length ? (
        <ul className="work">
          {first.map((s) => (
            <li key={s.ref}>
              <div>
                <em className={s.stage}>
                  {urgent[s.attention!]}
                  {s.waiting_seconds != null && " " + age(s.waiting_seconds)}
                </em>
                <strong>{s.brand}</strong>
                <span>
                  {s.awb}
                  {s.owner && " · With " + s.owner}
                </span>
                <button onClick={() => open(s.ref)}>Open case</button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p>Nobody is waiting for a person.</p>
      )}
      {data.count > first.length && (
        <p>
          Showing the {first.length} most urgent of {data.count}.{" "}
          <button onClick={() => show({ view: "attention" })}>Show all</button>
        </p>
      )}
      <h3>Nobody is waiting in these</h3>
      <ul className="work">
        {(
          [
            [
              "NOT_CONTACTED",
              uncontacted,
              "Not contacted yet",
              "The customer has not opened the greeting.",
            ],
            [
              "NO_REPLY",
              silent,
              "No reply",
              "The customer opened the greeting and did not answer the reminder.",
            ],
          ] as const
        ).map(([status, count, name, meaning]) => (
          <li key={status}>
            <div>
              <strong>
                {name} · {count.toLocaleString("en-IN")}
              </strong>
              <span>{meaning}</span>
              {count > 0 && (
                <button
                  aria-label={"Show cases: " + name}
                  onClick={() => show({ status })}
                >
                  Show cases
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Queue({
  token,
  open,
  views,
  show,
}: {
  token: string;
  views?: Views;
  show: (filter: Partial<Route>) => void;
  open: (id: string) => void;
}) {
  const { data, error, refresh } = useFeed<Report>(ops + "/queue", token);
  if (!data) return <p role="status">{error || "Loading queue…"}</p>;
  const lead = data.operator.role === "lead";
  const facts = {
    "Needs attention": views?.attention ?? "…",
    "Oldest waiting request": age(data.oldest_seconds),
    "New shipments to read": data.intake.waiting,
    "Worker restarts": data.restarts,
  };
  return (
    <div className="queue" role="region" aria-label="Queue" tabIndex={0}>
      {error && <p role="alert">{error}</p>}
      {data.alerts.length ? (
        <div role="alert">
          <ul className="alerts">
            {data.alerts.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </div>
      ) : views?.attention === 0 && !data.items.length ? (
        <p className="calm" role="status">
          Nobody is waiting, and every request to the TMS is confirmed.
        </p>
      ) : null}
      <dl>
        {Object.entries(facts).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <Cases {...{ token, open, show }} />
      <section>
        <h2>TMS requests</h2>
        {data.items.length ? (
          <ul className="work">
            {data.items.map((item) => (
              <Row
                key={item.identity}
                {...{ item, token, lead, open }}
                done={refresh}
              />
            ))}
          </ul>
        ) : (
          <p>Every request to the TMS is confirmed.</p>
        )}
        {data.total > data.items.length && (
          <p>
            Showing the oldest {data.items.length} of {data.total}.
          </p>
        )}
        {!lead && data.items.length > 0 && (
          <p>A lead can check, retry and close these.</p>
        )}
        {data.other_tenants_pending > 0 && (
          <p>
            {data.other_tenants_pending} more waiting in evaluation accounts,
            which this desk cannot open.
          </p>
        )}
      </section>
    </div>
  );
}
