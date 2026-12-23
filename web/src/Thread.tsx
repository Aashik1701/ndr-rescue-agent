import { useState, useRef, useLayoutEffect } from "react";
import {
  base,
  languages,
  reasons,
  request,
  statuses,
  time,
  useFeed,
  type Message,
  type Detail,
  type Operator,
} from "./api";
import { useReceipt } from "./PilotInbox";
export function Logo() {
  return (
    <svg width="36" height="36" viewBox="0 0 36 36" fill="none" aria-hidden>
      <rect width="36" height="36" rx="11" fill="#82e6bf" />
      <path
        d="M7 12l11-6 11 6v12l-11 6-11-6zM7 12l11 6 11-6M18 18v12M12 9l11 6v5"
        stroke="#083d38"
        strokeWidth="2"
        strokeLinejoin="round"
      />
    </svg>
  );
}
const suggestions: Record<string, string[]> = {
  en: ["Yes", "No"],
  hinglish: ["Haan", "Nahi"],
  hi: ["हाँ", "नहीं"],
  ta: ["ஆம்", "இல்லை"],
};
const speakers: Record<string, string> = {
  agent: "Delivery assistant",
  desk: "Support team",
  customer: "Customer",
};
const steps: Record<string, string> = {
  ndr: "Delivery failed",
  dispatch: "Greeting sent (simulated)",
  chat_delivery: "Greeting delivered (simulated)",
  chat_open: "Chat opened (simulated)",
  parse: "Understood as",
  confirmation: "Customer agreed",
  operation: "TMS request created",
  tms: "TMS",
  result: "Result",
  takeover: "Takeover",
  release: "Handed back",
  handoff: "Sent to the desk",
  opt_out: "Opted out",
  recovery: "Recovery",
  review: "Reviewed",
  retention: "Data deleted",
};
function TimelineText({ event }: { event: Message }) {
  if (event.role === "operation")
    return (
      <>
        Saved before sending · key <code>{event.text.slice(0, 12)}…</code>
      </>
    );
  if (event.role !== "ndr") return <>{event.text}</>;
  try {
    const n = JSON.parse(event.text);
    const failed = new Date(n.attempted_at).toLocaleString("en-IN");
    return (
      <pre>
        {[
          reasons[n.reason_code] ?? n.reason_code,
          "Delivery failed " + failed,
          "Reference " + n.ndr_id,
          "Payment " + n.payment_mode,
        ].join("\n")}
      </pre>
    );
  } catch {
    return <>{event.text}</>;
  }
}
function History({
  events,
  ops,
  timeline,
}: {
  events: Message[];
  ops: boolean;
  timeline: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && follow.current) el.scrollTop = el.scrollHeight;
  }, [events.at(-1)?.id]);
  let day = "";
  return (
    <div
      className={"history " + (timeline ? "audit" : "")}
      tabIndex={0}
      aria-label={timeline ? "Shipment history" : "Messages"}
      role="log"
      ref={ref}
      onScroll={(e) => {
        const el = e.currentTarget;
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
      }}
    >
      {events
        .filter((e) => timeline || speakers[e.role])
        .map((e) => {
          const date = new Date(e.at).toLocaleDateString("en-IN", {
            day: "numeric",
            month: "short",
            year: "numeric",
          });
          const show = date !== day;
          day = date;
          return (
            <div key={e.id}>
              {show && <div className="day">{date}</div>}
              <article
                data-message={e.id}
                data-role={e.role}
                className={(e.role === "customer") !== ops ? "mine" : ""}
              >
                {(ops || timeline) && (
                  <b>
                    {speakers[e.role] ||
                      steps[e.role] ||
                      e.role.replaceAll("_", " ")}
                    {e.actor && <span className="actor"> by {e.actor}</span>}
                  </b>
                )}
                <TimelineText event={e} />
                <time dateTime={e.at}>
                  {timeline
                    ? new Date(e.at).toLocaleTimeString("en-IN")
                    : time(e.at)}
                </time>
              </article>
            </div>
          );
        })}
      {!events.some((e) => timeline || speakers[e.role]) && (
        <p>No messages yet</p>
      )}
    </div>
  );
}
// Drafts only live in this tab's memory, including the retry ID.
const drafts = new Map<string, { text: string; submission: string }>();
export function Thread({
  id,
  token,
  back,
  changed,
  operator,
}: {
  id: string;
  token?: string;
  back?: () => void;
  changed?: () => void;
  operator?: Operator;
}) {
  const url = token ? base + "/" + id : "/api/chat/" + id;
  const { data: s, error, refresh } = useFeed<Detail>(url, token);
  useReceipt(url, token ? undefined : s?.receipt_id, s?.receipt_delivered, true);
  const [timeline, view] = useState(false);
  const [draft, update] = useState(() => drafts.get(url));
  const text = draft?.text ?? "";
  function edit(value: string) {
    const next = { text: value, submission: crypto.randomUUID() };
    if (value) drafts.set(url, next);
    else drafts.delete(url);
    update(next);
  }
  const input = useRef<HTMLInputElement>(null);
  const header = useRef<HTMLElement>(null);
  const loaded = !!s;
  useLayoutEffect(() => {
    if (token && loaded) header.current?.focus({ preventScroll: true });
  }, [token, loaded]);
  const [busy, setBusy] = useState(false);
  const [failure, fail] = useState("");
  async function send(action: string) {
    if (busy) return;
    setBusy(true);
    fail("");
    try {
      const result = await request<Detail>(
        url,
        token,
        token
          ? {
              action,
              submission: draft?.submission,
              text: action === "reply" ? text : undefined,
            }
          : { text, submission: draft?.submission },
      );
      refresh(result);
      if (action === "reply" && drafts.get(url) === draft) edit("");
      changed?.();
    } catch (e) {
      refresh();
      fail(
        e instanceof Error
          ? e.message
          : "Check the conversation before retrying",
      );
    } finally {
      setBusy(false);
      if (action === "reply" || action === "take")
        requestAnimationFrame(() => input.current?.focus());
    }
  }
  if (!s)
    return (
      <div className="notice" role="status">
        {error || "Loading conversation…"}
        {error && (
          <>
            <button onClick={() => refresh()}>Retry</button>
            {back ? (
              <button onClick={back}>Inbox</button>
            ) : (
              <a href="/">Enter another link</a>
            )}
          </>
        )}
      </div>
    );
  const human = s.status === "HUMAN";
  const agent = operator?.role !== "viewer";
  const other = !!s.owner && s.owner !== operator?.name;
  const lead = operator?.role === "lead";
  const mine = human && !other;
  const stopped = s.status === "OPTED_OUT";
  const closed =
    stopped || ["EXECUTING", "RESOLVED", "CLOSED"].includes(s.status);
  return (
    <section className={token ? "thread" : "thread chat"}>
      <header ref={header} tabIndex={-1}>
        {token ? (
          <button className="back" onClick={back}>
            ‹ Inbox
          </button>
        ) : (
          <Logo />
        )}
        <div>
          <strong>{token ? s.brand : "Dellivery"}</strong>
          <small>{token ? s.awb : s.brand + " · " + s.awb}</small>
        </div>
        {token ? (
          <>
            {agent && !stopped && s.opening_id && (
              <a href={"/inbox/" + id} target="_blank" rel="noopener noreferrer">Pilot inbox ↗</a>
            )}
            {agent && (
              <a href={"/chat/" + id} target="_blank" rel="noopener noreferrer">
                Open chat ↗
              </a>
            )}
            {agent && !closed && (!other || lead) && (
              <button
                className="primary"
                disabled={busy}
                onClick={() => send(mine ? "release" : "take")}
              >
                {mine ? "Hand back" : "Take over"}
              </button>
            )}
          </>
        ) : (
          <span>{human ? "Support team" : "Delivery support"}</span>
        )}
      </header>
      {token && (
        <>
          <div className="meta">
            <em className={s.status}>
              {human && s.owner ? "With " + s.owner : statuses[s.status]}
            </em>
            {reasons[s.reason]} · {languages[s.language]}
            {s.outcome && " · " + s.outcome.replaceAll("_", " ")}
            {s.remote_opt_out && " · TMS opt-out " + s.remote_opt_out}
            {s.remote_opt_out === "rejected" &&
              " · Review in TMS. Keep messaging blocked."}
          </div>
          <div className="tabs">
            {["Conversation", "Timeline"].map((tab, i) => (
              <button
                key={tab}
                aria-pressed={timeline === !!i}
                onClick={() => view(!!i)}
              >
                {tab}
              </button>
            ))}
          </div>
        </>
      )}
      {!token && (
        <div className="sandbox">
          Sandbox chat ·{" "}
          {stopped
            ? "Opted out"
            : human
              ? "Support team connected"
              : "Send STOP to opt out"}
        </div>
      )}
      <History
        key={String(timeline)}
        events={s.events}
        ops={!!token}
        timeline={timeline}
      />
      {!token && s.status === "AWAITING_CONFIRM" && !text && !busy && (
        <div className="suggestions" aria-label="Suggested replies">
          {suggestions[s.language]?.map((word) => (
            <button
              key={word}
              onClick={() => {
                edit(word);
                input.current?.focus();
              }}
            >
              {word}
            </button>
          ))}
        </div>
      )}
      {busy && (
        <div className="feedback" role="status">
          Sending…
        </div>
      )}
      {(failure || error) && (
        <div role="alert" className="feedback">
          {failure || error}{" "}
          {failure && draft?.text && "Draft saved. Retry with Send."}
          {error && <button onClick={() => refresh()}>Reconnect</button>}
        </div>
      )}
      {!timeline &&
        (stopped || (token && !(mine && agent)) ? (
          <footer>
            {stopped
              ? "Messaging stopped"
              : closed
                ? statuses[s.status]
                : s.status === "HANDOFF"
                  ? "Waiting for a team member"
                  : human
                    ? `${s.owner ?? "The desk"} is handling this conversation`
                    : agent
                      ? "Assistant active · Take over to reply"
                      : "Assistant active · Read only"}
          </footer>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim() && !busy) void send("reply");
            }}
          >
            <input
              ref={input}
              aria-label="Message"
              placeholder={token ? "Reply as support…" : "Message"}
              maxLength={1500}
              value={text}
              readOnly={busy}
              onChange={(e) => {
                fail("");
                edit(e.target.value);
              }}
            />
            <button
              className="primary"
              aria-label="Send"
              disabled={!text.trim() || busy}
            >
              <svg
                width="21"
                height="21"
                viewBox="0 0 24 24"
                fill="currentColor"
              >
                <path d="M2 3l21 9-21 9 2-8 11-1-11-1z" />
              </svg>
            </button>
          </form>
        ))}
    </section>
  );
}
