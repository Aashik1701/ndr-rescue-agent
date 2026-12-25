import {
  actions,
  day,
  reasons,
  time,
  type Change,
  type Detail,
  type Message,
} from "./api";
import { reason, states } from "./Queue";
import { dayName } from "./words";

/** A few words for each state, and whether the TMS has agreed to the change. */
const outcomes: Record<Change["state"], string> = {
  confirmed: "Confirmed by the TMS.",
  cancelled: "Cancelled before it was sent.",
  queued: states.queued[1],
  retrying: states.retrying[1],
  uncertain: states.uncertain[1],
  blocked: states.blocked[1],
  failed: "The TMS did not accept it.",
};
const badge = (state: Change["state"]) =>
  state === "confirmed"
    ? "Confirmed"
    : state === "cancelled"
      ? "Cancelled"
      : states[state][0];
const at = (value: string) => `${day(value, "en-IN", false)}, ${time(value)}`;
const slot = (c: Change) =>
  c.date ? `${dayName(c.date, "en")} · ${c.slot}` : "Slot no longer recorded";

/** The payment type is only known from the day the delivery failed. */
function payment(events: Message[]): string | undefined {
  try {
    return JSON.parse(events.find((e) => e.role === "ndr")!.text).payment_mode;
  } catch {
    return undefined;
  }
}

/** What our records say about the parcel. It never asks the TMS. */
export function Facts({ s }: { s: Detail }) {
  const changes = s.changes ?? [];
  const last = (action: string) =>
    changes.filter((c) => c.action === action).at(-1);
  const booking = last("reattempt");
  const prepaid = last("payment-mode");
  const paid = payment(s.events);
  const heard = s.events
    .filter((e) => e.role === "tms" && e.text.startsWith("Response"))
    .at(-1);
  const newest = changes.at(-1);
  const answer = heard
    ? `The TMS last answered a request on ${at(heard.at)}.`
    : changes.some((c) => c.state === "confirmed")
      ? "Confirmed by reading the shipment back."
      : changes.some((c) => c.sent_at)
        ? "The TMS has not answered yet."
        : "Nothing has been sent to the TMS.";
  return (
    <details className="facts">
      <summary>
        Shipment
        <span>
          {newest
            ? `${actions[newest.action] ?? newest.action} · ${badge(newest.state)}`
            : "No change requested"}
        </span>
      </summary>
      <dl>
        <div>
          <dt>Delivery failed</dt>
          <dd>
            {s.attempted_at ? at(s.attempted_at) : "Time not recorded"} ·{" "}
            {reasons[s.reason] ?? s.reason}
          </dd>
        </div>
        <div>
          <dt>New delivery slot</dt>
          <dd>
            {booking ? (
              <>
                {slot(booking)} (IST){" "}
                <em className={"state " + booking.state}>
                  {badge(booking.state)}
                </em>
              </>
            ) : (
              "None requested here"
            )}
          </dd>
        </div>
        <div>
          <dt>Payment</dt>
          <dd>
            {paid ? `${paid} when delivery failed` : "Not recorded"}
            {prepaid?.state === "confirmed" &&
              ". Payment link requested. We do not know if it is paid"}
          </dd>
        </div>
        <div>
          <dt>Delivered</dt>
          <dd>{s.delivered ? at(s.delivered) : "Not yet known"}</dd>
        </div>
      </dl>
      {changes.length > 0 && (
        <ul aria-label="Changes requested">
          {changes.map((c) => (
            <li key={c.created + c.action}>
              <strong>{actions[c.action] ?? c.action}</strong>{" "}
              <em className={"state " + c.state}>{badge(c.state)}</em>
              <small>
                Requested {at(c.created)}. {outcomes[c.state]}
                {c.state !== "confirmed" &&
                  c.error &&
                  ` Last result: ${reason(c.error)}.`}
                {c.finding &&
                  c.checked_at &&
                  ` Checked ${at(c.checked_at)}: ${c.finding}.`}
                {c.reviewed_at &&
                  ` Closed by ${c.reviewed_by ?? "the desk"}, ${at(c.reviewed_at)}.`}
              </small>
            </li>
          ))}
        </ul>
      )}
      <p>From our records. {answer} The shipment may have changed since.</p>
    </details>
  );
}
