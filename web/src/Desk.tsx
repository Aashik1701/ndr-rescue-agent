import { useEffect, useState, useRef } from "react";
import {
  age,
  base,
  languages,
  reasons,
  statuses,
  when,
  urgent,
  useFeed,
  type Operator,
  type Shipment,
} from "./api";
import { dropDesk } from "./drafts";
import { Logo } from "./Logo";
import { Thread } from "./Thread";
import { Queue } from "./Queue";
import { savedSearch, saveSearch, start, useRoute } from "./route";
type Inbox = {
  items: Shipment[];
  count: number;
  views: { attention: number; mine: number };
  brands: string[];
  sync: string;
  pending: number;
  operator: Operator;
  metrics: {
    eligible: number;
    opened: number;
    replied: number;
    dispatched: number;
    [key: `${"dispatch" | "delivery"}_${string}`]: number | null;
    contacted: number;
    resolved: number;
    scheduled: number;
    rescued: number | null;
    median: number | null;
    handoffs: number;
    cost: number;
    cost_per_rescue: number | null;
  };
};
function Metrics({ metrics: m }: { metrics: Inbox["metrics"] }) {
  const [expanded, expand] = useState(false);
  const values = {
    "Chat delivered (sim.)": m.contacted,
    Resolved: m.resolved,
    "Re-attempt scheduled": m.scheduled,
    Rescued: m.rescued === null ? "Not yet known" : m.rescued.toFixed(1) + "%",
    "Median resolution":
      m.median === null
        ? "—"
        : m.median < 60
          ? Math.round(m.median) + "s"
          : Math.round(m.median / 60) + "m",
    Handoffs: m.handoffs,
    "Model cost per rescue":
      m.cost_per_rescue === null
        ? "Not yet known"
        : "₹" + m.cost_per_rescue.toFixed(2),
    "Model cost": "₹" + m.cost.toFixed(2),
  };
  return (
    <div className={"metrics " + (expanded ? "expanded" : "")}>
      {Object.entries(values).map(([k, v]) => (
        <div key={k}>
          <small>{k}</small>
          <b className={v === "Not yet known" ? "unknown" : ""}>{v}</b>
        </div>
      ))}
      <button aria-expanded={expanded} onClick={() => expand(!expanded)}>
        {expanded ? "Less ↑" : "Metrics ↓"}
      </button>
    </div>
  );
}
function Reach({ metrics: m }: { metrics: Inbox["metrics"] }) {
  const minutes = (n: number | null) =>
    n === null ? "—" : (n / 60).toFixed(1);
  return (
    <details className="reach">
      <summary>
        Simulated inbox · {m.dispatched} dispatched · {m.contacted} delivered ·{" "}
        {m.opened} opened · {m.replied} replied
      </summary>
      <p>
        From failed attempt · {m.eligible} eligible openings · times in minutes.
        Delivery requires a browser receipt.
      </p>
      {(["dispatch", "delivery"] as const).map((stage) => {
        const pct = m[`${stage}_within_30m_pct`];
        return (
          <p key={stage}>
            <strong>{stage === "dispatch" ? "Dispatch" : "Delivery"}</strong>
            {" · ≤30 min "}
            {pct === null ? "—" : pct.toFixed(1) + "%"}
            {" · p50 / p95 "}
            {minutes(m[`${stage}_p50_seconds`])} /{" "}
            {minutes(m[`${stage}_p95_seconds`])}
            {" · Pending "}
            {m[`${stage}_pending`]}
            {" · Overdue "}
            {m[`${stage}_overdue`]}
            {" · Oldest pending "}
            {minutes(m[`${stage}_oldest_seconds`])}
            {" · Unknown "}
            {m[`${stage}_unknown`]}
          </p>
        );
      })}
    </details>
  );
}
/** Leaving on purpose clears everything, because the next person may not be you. */
function logout() {
  dropDesk();
  sessionStorage.removeItem("ops");
  sessionStorage.removeItem("ops-search");
  location.replace("/ops");
}
function reason(s: Shipment) {
  if (!s.attention) return when(s.updated);
  const label = urgent[s.attention];
  return s.waiting_seconds == null
    ? label
    : `${label} ${age(s.waiting_seconds)}`;
}
export function Desk({ token }: { token: string }) {
  const { route, go, close } = useRoute();
  const { tab, page, open, ...filters } = route;
  const [q, write] = useState(savedSearch);
  // Search once typing pauses, not on every key.
  const [typed, search] = useState(q);
  useEffect(() => {
    saveSearch(q);
    const timer = window.setTimeout(() => search(q), 250);
    return () => clearTimeout(timer);
  }, [q]);
  useEffect(() => {
    document.title = "Rescue desk · Dellivery";
  }, []);
  const offset = (page - 1) * 40;
  const { data, error, refresh, loading } = useFeed<Inbox>(
    base +
      "?" +
      new URLSearchParams({ ...filters, q: typed, offset: String(offset) }),
    token,
  );
  const options = {
    status: statuses,
    reason: reasons,
    language: languages,
    brand: Object.fromEntries(
      // Keep a brand from the address in the list even if it has no cases.
      [...new Set([...(data?.brands ?? []), filters.brand])]
        .filter(Boolean)
        .map((b) => [b, b]),
    ),
  };
  const filtered = !!q || Object.values(filters).some(Boolean);
  const list = useRef<HTMLDivElement>(null);
  // Cases may be answered or filtered away while a later page is open.
  const past = !loading && !!data?.count && offset >= data.count;
  useEffect(() => {
    if (past) go({ page: Math.ceil(data!.count / 40) }, true);
  }, [past]);
  // When a case closes, with the button or with Back, return to its row.
  const last = useRef(open);
  useEffect(() => {
    const row = last.current;
    last.current = open;
    if (row && !open)
      list.current?.querySelector<HTMLElement>(`[data-ref="${row}"]`)?.focus();
  }, [open]);
  function change(next: Partial<typeof filters>) {
    go({ ...next, page: 1, open: "" });
  }
  function turn(to: number) {
    list.current?.scrollTo(0, 0);
    go({ page: to, open: "" });
  }
  function reset() {
    write("");
    go({ ...start });
  }
  return (
    <div className="desk">
      <nav>
        <Logo />
        <h1>Dellivery</h1>
        <span>Rescue desk</span>
        <div className="views">
          {(["inbox", "queue"] as const).map((v) => (
            <button
              key={v}
              aria-pressed={tab === v}
              onClick={() => go({ tab: v })}
            >
              {v === "inbox" ? "Inbox" : "Queue"}
            </button>
          ))}
        </div>
        <a href="/" className="pilot">
          Sandbox
        </a>
        <small title={data?.pending + " queued shipments"}>
          {error ? "Reconnecting" : "TMS · " + (data?.sync ?? "Starting")}
        </small>
        <button
          onClick={logout}
          title={data && `${data.operator.name} · ${data.operator.role}`}
        >
          Sign out{data && " " + data.operator.name}
        </button>
      </nav>
      {error && (
        <div className="feedback" role="alert">
          {error} <button onClick={() => refresh()}>Retry</button>
        </div>
      )}
      {tab === "queue" ? (
        <Queue
          token={token}
          waiting={() => {
            write("");
            go({ ...start, status: "HANDOFF" });
          }}
          open={(ref) => go({ tab: "inbox", open: ref })}
        />
      ) : data ? (
        <>
          <Metrics metrics={data.metrics} />
          <Reach metrics={data.metrics} />
          <div className={"workspace " + (open ? "opened" : "")}>
            <aside>
              <div className="filters">
                <h2>
                  Inbox{" "}
                  <span>{loading ? "…" : data.count.toLocaleString()}</span>
                  {filtered && (
                    <button className="clear" onClick={reset}>
                      Clear filters
                    </button>
                  )}
                </h2>
                <div className="scopes" role="group" aria-label="Cases to show">
                  {[
                    ["", "All"],
                    ["attention", `Needs attention ${data.views.attention}`],
                    ...(data.operator.role === "viewer"
                      ? []
                      : [["mine", `Mine ${data.views.mine}`]]),
                  ].map(([value, label]) => (
                    <button
                      key={value}
                      aria-pressed={filters.view === value}
                      onClick={() => change({ view: value })}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <input
                  type="search"
                  aria-label="Search shipments"
                  placeholder="Search AWB or brand"
                  value={q}
                  maxLength={100}
                  onChange={(e) => {
                    write(e.target.value);
                    // A new search starts at the top. It adds no step to Back.
                    go({ page: 1, open: "" }, true);
                  }}
                />
                {(Object.keys(options) as (keyof typeof options)[]).map((k) => (
                  <select
                    key={k}
                    aria-label={k}
                    value={filters[k]}
                    onChange={(e) => change({ [k]: e.target.value })}
                  >
                    <option value="">
                      All {k === "status" ? "statuses" : k + "s"}
                    </option>
                    {Object.entries(options[k]).map(([v, label]) => (
                      <option key={v} value={v}>
                        {label}
                      </option>
                    ))}
                  </select>
                ))}
              </div>
              <div className="rows" ref={list} aria-busy={loading}>
                {!loading &&
                  data.items.map((s) => (
                    <button
                      className="row"
                      key={s.id}
                      data-ref={s.ref}
                      aria-current={open === s.ref}
                      onClick={() => go({ open: s.ref })}
                    >
                      <strong>{s.brand}</strong>
                      <small
                        className={
                          s.attention && s.attention !== "no_reply"
                            ? "urgent"
                            : ""
                        }
                      >
                        {reason(s)}
                      </small>
                      <small>
                        {s.awb} · {languages[s.language]}
                      </small>
                      <span>{reasons[s.reason]}</span>
                      <em className={s.status}>
                        {s.remote_opt_out
                          ? "TMS opt-out " + s.remote_opt_out
                          : s.status === "HUMAN" && s.owner
                            ? "With " + s.owner
                            : statuses[s.status]}
                      </em>
                    </button>
                  ))}
                {loading ? (
                  <p role="status">
                    {error ? "Waiting for connection…" : "Finding shipments…"}
                  </p>
                ) : (
                  !data.items.length && (
                    <p>
                      {data.views.attention === 0 &&
                      filters.view === "attention"
                        ? "Nobody is waiting. New cases appear here by themselves."
                        : filtered
                          ? "No matching shipments. Try clearing the filters."
                          : "No shipments yet. Incoming cases will appear here."}
                    </p>
                  )
                )}
              </div>
              <footer>
                <button
                  disabled={loading || !offset}
                  onClick={() => turn(page - 1)}
                >
                  Previous
                </button>
                <span>
                  {loading
                    ? "Updating…"
                    : (data.count ? offset + 1 : 0) +
                      "–" +
                      (offset + data.items.length) +
                      " of " +
                      data.count}
                </span>
                <button
                  disabled={loading || offset + 40 >= data.count}
                  onClick={() => turn(page + 1)}
                >
                  Next
                </button>
              </footer>
            </aside>
            {open ? (
              <Thread
                key={open}
                id={open}
                token={token}
                operator={data.operator}
                back={close}
                changed={refresh}
              />
            ) : (
              <div className="empty">
                <Logo />
                <h2>Delivery conversations</h2>
                <p>
                  Choose a shipment from the inbox to review messages, open the
                  customer chat or take over.
                </p>
                <small>
                  {data.pending
                    ? data.pending.toLocaleString() +
                      " shipments queued for verification"
                    : "Intake · " + data.sync}
                </small>
              </div>
            )}
          </div>
        </>
      ) : (
        !error && <p>Loading shipments…</p>
      )}
    </div>
  );
}
