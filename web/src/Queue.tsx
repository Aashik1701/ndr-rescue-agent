import { useState } from "react";
import { actions, age, ops, request, useFeed, type Operator } from "./api";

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
  handoffs: { waiting: number; oldest_seconds: number | null };
  workers: Record<string, { seconds: number }>;
  restarts: number;
  intake: { sync: string; waiting: number };
  other_tenants_pending: number;
  alerts: string[];
  operator: Operator;
};
type Measure = {
  name: string;
  unit: string;
  value: number | null;
  target: string;
  numerator: number | null;
  denominator: number | null;
  pending: number;
  unknown: number;
  note: string;
};
type Pilot = {
  shipments: number;
  observation_days: number;
  measures: Measure[];
  cost: { model_inr: number; model_inr_per_delivered: number | null };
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
          <button disabled={busy} onClick={() => act("check")}>
            Check TMS
          </button>
        )}
        {lead && item.status === "pending" && (
          <button disabled={busy} onClick={() => act("retry")}>
            Retry now
          </button>
        )}
        {lead && item.status === "rejected" && !closing && (
          <button disabled={busy} onClick={() => close(true)}>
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
          <button className="primary" disabled={busy || !note.trim()}>
            Save
          </button>
          <button type="button" onClick={() => close(false)}>
            Cancel
          </button>
        </form>
      )}
      {failure && <p role="alert">{failure}</p>}
    </li>
  );
}

function PilotTable({ token }: { token: string }) {
  const { data, error } = useFeed<Pilot>(ops + "/pilot", token, 30000);
  if (!data) return <p role="status">{error || "Loading measures…"}</p>;
  const shown = (m: Measure) =>
    m.value === null
      ? "Not yet known"
      : m.unit === "s"
        ? age(m.value)
        : m.value.toFixed(1) + "%";
  return (
    <>
      <div
        className="scroll"
        role="region"
        aria-label="Pilot measures table"
        tabIndex={0}
      >
        <table>
          <thead>
            <tr>
              <th>Measure</th>
              <th>Now</th>
              <th>Target</th>
              <th>Counted</th>
              <th>Pending</th>
              <th>Unknown</th>
            </tr>
          </thead>
          <tbody>
            {data.measures.map((m) => (
              <tr key={m.name}>
                <th scope="row">
                  {m.name}
                  <small>{m.note}</small>
                </th>
                <td>{shown(m)}</td>
                <td>{m.unit === "s" ? "below 2h" : m.target}</td>
                <td>
                  {m.numerator !== null && m.numerator + " of "}
                  {m.denominator ?? "unknown"}
                </td>
                <td>{m.pending}</td>
                <td>{m.unknown}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        {data.shipments} unique shipments. Sandbox data, not pilot results.
        Model cost ₹{data.cost.model_inr.toFixed(2)}, per delivered shipment{" "}
        {data.cost.model_inr_per_delivered === null
          ? "not yet known"
          : "₹" + data.cost.model_inr_per_delivered.toFixed(2)}
        . Staff, hosting and messaging costs are not measured.
      </p>
    </>
  );
}

export function Queue({
  token,
  open,
  waiting,
}: {
  token: string;
  waiting: () => void;
  open: (id: string) => void;
}) {
  const { data, error, refresh } = useFeed<Report>(ops + "/queue", token);
  if (!data) return <p role="status">{error || "Loading queue…"}</p>;
  const lead = data.operator.role === "lead";
  const facts = {
    "Oldest waiting request": age(data.oldest_seconds),
    "Waiting for the desk": data.handoffs.waiting,
    "Longest desk wait": age(data.handoffs.oldest_seconds),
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
      ) : (
        <p className="calm" role="status">
          Nothing needs attention.
        </p>
      )}
      <dl>
        {Object.entries(facts).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>
              {v}
              {k === "Waiting for the desk" && data.handoffs.waiting > 0 && (
                <button onClick={waiting}>Show cases</button>
              )}
            </dd>
          </div>
        ))}
      </dl>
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
      <section>
        <h2>Pilot measures</h2>
        <PilotTable token={token} />
      </section>
    </div>
  );
}
