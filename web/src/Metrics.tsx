import { Source } from "./Source";
import { useState, type ReactNode } from "react";
import { age, day, ops, time, useFeed } from "./api";
import type { Route } from "./route";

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
  as_of: string;
  first: string | null;
  last: string | null;
  summary: {
    greeted: number;
    reached: number;
    replied: number;
    resolved: number;
    booked: number;
    address: number;
    prepaid: number;
    sent_back: number;
    delivered: number;
    mature: number;
    mature_delivered: number;
    median_seconds: number | null;
    timed: number;
    person: number;
    silent: number;
    uncontacted: number;
    stopped: number;
    model: boolean;
  };
  observation_days: number;
  measures: Measure[];
  cost: { model_inr: number; model_inr_per_delivered: number | null };
};
const unknown = "Not yet known";
const n = (value: number) => value.toLocaleString("en-IN");
const of = (part: number, whole: number) => `${n(part)} of ${n(whole)}`;
const rupees = (value: number) => "₹" + value.toFixed(2);
const rate = (part: number, whole: number) =>
  whole ? ((100 * part) / whole).toFixed(1) + "%" : unknown;

/** Each figure: name, value, what it is out of, and what it means. */
function figures(d: Pilot): [string, string, string, string][] {
  const s = d.summary;
  const early = s.delivered - s.mature_delivered;
  const young = s.booked - s.mature;
  return [
    [
      "Greeting reached",
      n(s.reached),
      `of ${n(d.shipments)} shipments`,
      "The customer opened the greeting in the simulated inbox, or wrote to us. No real message is sent.",
    ],
    [
      "Not contacted yet",
      n(s.uncontacted),
      `of ${n(d.shipments)} shipments`,
      "Nobody has opened the greeting, so these customers have not ignored us. This is a simulated inbox: a real channel would have to deliver it.",
    ],
    [
      "No reply",
      n(s.silent),
      `of ${n(s.reached)} reached`,
      "The greeting reached them, and they answered neither it nor the one reminder. If they write later, they leave this count.",
    ],
    [
      "Needed a person",
      n(s.person),
      `of ${n(d.shipments)} shipments`,
      "Sent to the desk, or taken over by it, at least once. Silent customers are counted apart.",
    ],
    [
      "Accepted by the TMS",
      n(s.resolved),
      `of ${n(d.shipments)} shipments`,
      `The customer agreed and the TMS accepted the change: ${s.booked} new slot, ${s.address} new address, ${s.prepaid} prepaid, ${s.sent_back} return. It does not mean a parcel arrived.`,
    ],
    [
      "Re-attempt scheduled",
      n(s.booked),
      `of ${n(d.shipments)} shipments`,
      "A new delivery slot the TMS accepted. It is not a delivery.",
    ],
    [
      "Rescued",
      rate(s.mature_delivered, s.mature),
      s.mature
        ? of(s.mature_delivered, s.mature) + " due"
        : young
          ? `${n(young)} booked, too early`
          : "no new slot yet",
      `The TMS shows DELIVERED, out of new slots booked at least ${d.observation_days} days ago. ${n(young)} booked later and still waiting, ${n(early)} of them already delivered.`,
    ],
    [
      "Time to accept",
      s.median_seconds === null ? unknown : age(s.median_seconds),
      s.timed ? `median of ${n(s.timed)}` : "no result yet",
      `From the failed delivery to the TMS accepting a change. Leaves out ${n(d.shipments - s.resolved)} shipments with no result yet, which are often the hard ones.`,
    ],
    [
      "Model cost",
      rupees(d.cost.model_inr),
      s.model ? "as reported" : "no model in use",
      s.model
        ? "From the usage the model provider reports. A call that reports no usage counts as zero. Staff, hosting and messaging are not measured."
        : "No model is connected now. Staff, hosting and messaging are not measured.",
    ],
  ];
}

/** The figures above the inbox: every shipment since the desk opened. */
export function Strip({ token }: { token: string }) {
  const { data, error } = useFeed<Pilot>(ops + "/pilot", token, 30000);
  const [expanded, expand] = useState(false);
  const [explained, explain] = useState(false);
  if (!data)
    return (
      <p className="period" role="status">
        {error || "Loading metrics…"}
      </p>
    );
  return (
    <>
      <div className={"metrics " + (expanded ? "expanded" : "")}>
        {figures(data).map(([name, value, whole]) => (
          <div key={name}>
            <small>{name}</small>
            <b className={value === unknown ? "unknown" : ""}>{value}</b>
            <small>{whole}</small>
          </div>
        ))}
        <button aria-expanded={expanded} onClick={() => expand(!expanded)}>
          {expanded ? "Less ↑" : "Metrics ↓"}
        </button>
      </div>
      <p className="period">
        {data.first ? `All shipments since ${day(data.first)}. ` : ""}
        <button aria-expanded={explained} onClick={() => explain(!explained)}>
          What these numbers mean
        </button>
        <Source />
      </p>
      {explained && (
        <div className="over">
          <div
            className="meanings"
            role="region"
            aria-label="What these numbers mean"
            tabIndex={0}
          >
            <dl>
              {figures(data).map(([name, , , meaning]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{meaning}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      )}
    </>
  );
}

export const periods: Record<string, string> = {
  today: "Today",
  week: "Last 7 days",
  month: "Last 28 days",
  dates: "Choose dates",
};
/** A calendar day in India, moved by whole days. */
function shift(date: string, days: number) {
  const moved = new Date(date + "T12:00:00Z");
  moved.setUTCDate(moved.getUTCDate() + days);
  return moved.toISOString().slice(0, 10);
}
const midnight = (date: string) => date + "T00:00:00+05:30";
function range(route: Route): { start?: string; end?: string } {
  const today = new Date().toLocaleDateString("en-CA", {
    timeZone: "Asia/Kolkata",
  });
  const back = { today: 0, week: 6, month: 27 }[route.period];
  if (back !== undefined) return { start: midnight(shift(today, -back)) };
  if (route.period !== "dates") return {};
  return {
    ...(route.from && { start: midnight(route.from) }),
    // The last day counts in full.
    ...(route.to && { end: midnight(shift(route.to, 1)) }),
  };
}

export function Metrics({
  token,
  route,
  brands,
  go,
  children,
}: {
  children?: ReactNode;
  token: string;
  route: Route;
  brands: Record<string, string>;
  go: (change: Partial<Route>, replace?: boolean) => void;
}) {
  const backwards =
    route.period === "dates" &&
    !!route.from &&
    !!route.to &&
    route.from > route.to;
  const query = new URLSearchParams({
    ...(backwards ? {} : range(route)),
    ...(route.brand && { brand: route.brand }),
  });
  const { data, error, loading } = useFeed<Pilot>(
    ops + "/pilot" + (query.size ? "?" + query : ""),
    token,
    30000,
  );
  const shown = (m: Measure) =>
    m.value === null
      ? unknown
      : m.unit === "s"
        ? age(m.value)
        : m.value.toFixed(1) + "%";
  return (
    <div className="queue" role="region" aria-label="Metrics" tabIndex={0}>
      <h2>Metrics</h2>
      <div className="range" role="group" aria-label="What to count">
        <label>
          Shipments received
          <select
            value={route.period}
            onChange={(e) => go({ period: e.target.value }, true)}
          >
            <option value="">All time</option>
            {Object.entries(periods).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {route.period === "dates" &&
          (["from", "to"] as const).map((key) => (
            <label key={key}>
              {key === "from" ? "First day" : "Last day"}
              <input
                type="date"
                value={route[key]}
                onChange={(e) => go({ [key]: e.target.value }, true)}
              />
            </label>
          ))}
        <label>
          Brand
          <select
            value={route.brand}
            onChange={(e) => go({ brand: e.target.value }, true)}
          >
            <option value="">All brands</option>
            {Object.keys(brands).map((b) => (
              <option key={b}>{b}</option>
            ))}
          </select>
        </label>
      </div>
      {backwards ? (
        <p role="alert">The first day is after the last day.</p>
      ) : !data || loading ? (
        <p role="status">{error || "Counting…"}</p>
      ) : (
        <>
          {error && <p role="alert">{error} These numbers may be old.</p>}
          <p role="status">
            {data.shipments ? (
              <>
                <strong>
                  {n(data.shipments)}{" "}
                  {data.shipments === 1 ? "shipment" : "shipments"}
                </strong>
                , received{" "}
                {day(data.first!) === day(data.last!)
                  ? day(data.first!)
                  : `${day(data.first!)} to ${day(data.last!)}`}
                . Counted at {time(data.as_of)} (IST).
              </>
            ) : (
              "No shipments were received in this period."
            )}{" "}
            Each parcel counts once, by the day we first received it. What
            happened to it later is included. Sandbox data, not pilot results.
          </p>
          {data.shipments > 0 && (
            <>
              <section>
                <h3>Summary</h3>
                <dl className="figures">
                  {[
                    ...figures(data),
                    [
                      "Replied",
                      n(data.summary.replied),
                      `of ${n(data.summary.reached)} reached`,
                      "The customer wrote in the web chat.",
                    ],
                    [
                      "Opted out",
                      n(data.summary.stopped),
                      `of ${n(data.shipments)} shipments`,
                      "STOP covers every parcel on a phone number, so one STOP can add several.",
                    ],
                    [
                      "Model cost per delivery",
                      data.cost.model_inr_per_delivered === null
                        ? unknown
                        : rupees(data.cost.model_inr_per_delivered),
                      "model only",
                      "Model cost of all these shipments, divided by the parcels delivered. It is not the cost of a rescue.",
                    ],
                  ].map(([name, value, whole, meaning]) => (
                    <div key={name}>
                      <dt>{name}</dt>
                      <dd>
                        <b className={value === unknown ? "unknown" : ""}>
                          {value}
                        </b>{" "}
                        <span>{whole}</span>
                        <small>{meaning}</small>
                      </dd>
                    </div>
                  ))}
                </dl>
              </section>
              <section>
                <h3>Pilot measures</h3>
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
                  <strong>Pending</strong> can still change.{" "}
                  <strong>Unknown</strong> means there is no evidence, and it is
                  never shown as zero.
                </p>
              </section>
            </>
          )}
          {children}
        </>
      )}
    </div>
  );
}
