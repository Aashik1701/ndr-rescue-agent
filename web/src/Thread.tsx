import { useEffect, useState, useRef, useLayoutEffect } from "react";
import {
  base,
  day,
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
import { Missing } from "./Entry";
import { Logo } from "./Logo";
import { Agreement, readable } from "./Agreement";
import { Choices } from "./Choices";
import { Facts } from "./Facts";
import { reason } from "./Queue";
import { current, load, save, type Draft } from "./drafts";
import { names, script, tags, words } from "./words";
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
  language: "Customer chose a language",
};
/** The answer at that moment. A later retry can still change it. */
const results: Record<string, string> = {
  confirmed: "Confirmed by the TMS",
  pending: "Not confirmed yet",
  rejected: "Not accepted by the TMS",
  handoff: "Not sent. The desk must review it",
};
function TimelineText({ event }: { event: Message }) {
  if (event.role === "operation")
    return (
      <>
        Saved before sending · key <code>{event.text.slice(0, 12)}…</code>
      </>
    );
  if (["parse", "confirmation", "language"].includes(event.role))
    return <>{readable(event.text.replace("Customer confirmed ", ""))}</>;
  if (event.role === "result") {
    const [status, code] = event.text.split(" · ");
    return (
      <>
        {results[status] ?? status}
        {code && ` · ${reason(code)}`}
      </>
    );
  }
  if (event.role !== "ndr") return <>{event.text}</>;
  try {
    const n = JSON.parse(event.text);
    const failed = `${day(n.attempted_at)}, ${time(n.attempted_at)} IST`;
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
  status,
  empty = "No messages yet",
  locale,
  children,
}: {
  events: Message[];
  empty?: string;
  locale?: string;
  ops: boolean;
  timeline: boolean;
  status: string;
  children?: React.ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && follow.current) el.scrollTop = timeline ? 0 : el.scrollHeight;
  }, [events.at(-1)?.id]);
  let shown = "";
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
      {children}
      {timeline && <Agreement events={events} status={status} />}
      {events
        .filter((e) => timeline || speakers[e.role])
        .map((e) => {
          const date = day(e.at, locale);
          const show = date !== shown;
          shown = date;
          return (
            <div key={e.id}>
              {show && <div className="day">{date} · IST</div>}
              <article
                data-message={e.id}
                data-role={e.role}
                lang={speakers[e.role] ? script(e.text) : undefined}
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
                <time dateTime={e.at}>{time(e.at, timeline)}</time>
              </article>
            </div>
          );
        })}
      {!events.some((e) => timeline || speakers[e.role]) && <p>{empty}</p>}
    </div>
  );
}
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
  const { data: s, error, missing, refresh } = useFeed<Detail>(url, token);
  useReceipt(
    url,
    token ? undefined : s?.receipt_id,
    s?.receipt_delivered,
    true,
  );
  const [timeline, view] = useState(false);
  const [draft, update] = useState(() => load(url, !token));
  const text = draft?.text ?? "";
  function keep(next: Draft) {
    save(url, next, !token);
    update(next);
    return next;
  }
  const edit = (value: string) =>
    keep({ text: value, submission: crypto.randomUUID() });
  const input = useRef<HTMLInputElement>(null);
  const header = useRef<HTMLElement>(null);
  const loaded = !!s;
  useLayoutEffect(() => {
    if (token && loaded) header.current?.focus({ preventScroll: true });
  }, [token, loaded]);
  const [busy, setBusy] = useState(false);
  const [failure, fail] = useState("");
  const [notice, tell] = useState("");
  const control = useRef<HTMLButtonElement>(null);
  const acted = useRef("");
  // A disabled button loses focus. Once it works again, put the focus back.
  useEffect(() => {
    if (busy || !acted.current) return;
    const release = acted.current === "release";
    acted.current = "";
    ((!release && input.current) || control.current)?.focus();
  }, [busy]);
  // The message arrived but its answer was lost. The chat already shows it, so do
  // not ask for it again. Nothing may be sent after an opt-out or a deletion.
  const arrived =
    draft?.after !== undefined &&
    s?.events.some(
      (e) =>
        e.role === "customer" &&
        e.id > draft.after! &&
        e.text.trim() === draft.text.trim(),
    );
  const over = missing || s?.cleared || s?.status === "OPTED_OUT";
  useEffect(() => {
    if (token || busy || !text || !(arrived || over)) return;
    edit("");
    fail("");
  }, [token, busy, text, arrived, over]);
  const w = words[(!token && s?.language) || "en"] ?? words.en;
  useEffect(() => {
    if (token || !s) return;
    document.documentElement.lang = tags[s.language] ?? "en";
    document.title = s.brand + " · Dellivery";
  }, [token, s?.language, s?.brand]);
  async function speak(language: string) {
    if (busy) return;
    setBusy(true);
    fail("");
    try {
      refresh(
        await request<Detail>(url + "/language", undefined, { language }),
      );
    } catch {
      refresh();
      fail(w.offline);
    } finally {
      setBusy(false);
    }
  }
  function suggest(value: string) {
    edit(value);
    input.current?.focus();
  }
  async function send(action: string) {
    if (busy) return;
    setBusy(true);
    fail("");
    tell("");
    const sent =
      !token && draft
        ? keep({ ...draft, after: draft.after ?? s?.events.at(-1)?.id ?? 0 })
        : draft;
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
          : {
              text,
              submission: draft?.submission,
              seen: s?.events.at(-1)?.id,
            },
      );
      refresh(result);
      if (action === "reply" && current(url) === sent) edit("");
      if (action === "release")
        tell(
          "Handed back. The assistant will answer the customer's next message.",
        );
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
      acted.current = action;
    }
  }
  if (missing && !token) return <Missing chat />;
  // Same answer for a deleted case, a wrong link and another company's case.
  if (missing && back)
    return (
      <div className="notice" role="alert">
        This case is not available on this desk.
        <button autoFocus onClick={back}>
          Back to inbox
        </button>
      </div>
    );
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
  const open = s.status.startsWith("AWAITING");
  // Who spoke last tells a customer whether a person has answered yet.
  const spoken = s.events.filter((e) => speakers[e.role]);
  const last = spoken.at(-1)?.role;
  const answered = spoken.some((e) => e.role === "desk");
  const asked = spoken.filter((e) => e.role === "agent").at(-1)?.id ?? 0;
  const added = last === "customer" && spoken.at(-1)!.id > asked;
  const state =
    {
      EXECUTING: w.noted,
      RESOLVED: w.done,
      HANDOFF: added ? w.saved : w.person,
      HUMAN: added ? w.saved : answered ? w.desk : w.joined,
      CLOSED: w.closed,
      OPTED_OUT: w.stopped,
    }[s.status] ?? (open && last && last !== "agent" ? w.resumed : undefined);
  const hint = !token && s.status === "AWAITING_ADDRESS";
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
          {token ? <h2>{s.brand}</h2> : <h1>Dellivery</h1>}
          <small>{token ? s.awb : s.brand + " · " + s.awb}</small>
        </div>
        {token ? (
          <>
            {agent && !stopped && s.opening_id && (
              <a
                href={"/inbox/" + s.id}
                target="_blank"
                rel="noopener noreferrer"
              >
                Pilot inbox ↗
              </a>
            )}
            {agent && (
              <a
                href={"/chat/" + s.id}
                target="_blank"
                rel="noopener noreferrer"
              >
                Open chat ↗
              </a>
            )}
            {agent && !closed && (!other || lead) && (
              <button
                ref={control}
                className="primary"
                disabled={busy}
                onClick={() => send(mine ? "release" : "take")}
              >
                {mine ? "Hand back" : "Take over"}
              </button>
            )}
          </>
        ) : (
          <select
            aria-label={w.language}
            value={s.language}
            disabled={stopped}
            onChange={(e) => void speak(e.target.value)}
          >
            {(s.languages ?? [s.language]).map((l) => (
              <option key={l} value={l} lang={tags[l]}>
                {names[l]}
              </option>
            ))}
          </select>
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
          <Facts s={s} />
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
        <div className="sandbox">Sandbox chat{!stopped && " · " + w.stop}</div>
      )}
      <History
        key={String(timeline)}
        events={s.events}
        ops={!!token}
        timeline={timeline}
        status={s.status}
        locale={token || s.language === "hinglish" ? "en-IN" : tags[s.language]}
        empty={s.cleared ? w.cleared : undefined}
      >
        {!token && open && !s.events.some((e) => e.role === "customer") && (
          <div className="welcome">
            <p>{w.intro}</p>
            <p>
              <strong>{w.agree}</strong>
            </p>
          </div>
        )}
      </History>
      {!token && state && (
        <div className="state-line" role="status">
          {state}
        </div>
      )}
      {!token && open && !text && !busy && (
        <Choices key={s.status + s.events.at(-1)?.id} s={s} fill={suggest} />
      )}
      {notice && !busy && (
        <div className="feedback" role="status">
          {notice}
        </div>
      )}
      {busy && (
        <div className="feedback" role="status">
          {w.sending}
        </div>
      )}
      {(failure || error) && (
        <div role="alert" className="feedback">
          {token
            ? (failure || error) +
              (failure && draft?.text ? " Draft saved. Retry with Send." : "")
            : failure && draft?.text
              ? w.failed
              : w.offline}{" "}
          {error && (
            <button onClick={() => refresh()}>
              {token ? "Reconnect" : w.retry}
            </button>
          )}
        </div>
      )}
      {!timeline &&
        (stopped && !token ? null : stopped || (token && !(mine && agent)) ? (
          <footer>
            {stopped
              ? "Messaging stopped"
              : closed
                ? s.status === "RESOLVED"
                  ? "Resolved · If the customer writes again, the case opens for takeover"
                  : statuses[s.status]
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
            className={hint ? "hinted" : ""}
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim() && !busy) void send("reply");
            }}
          >
            {hint && <small id="hint">{w.format}</small>}
            <input
              ref={input}
              aria-label={w.message}
              aria-describedby={hint ? "hint" : undefined}
              placeholder={token ? "Reply as support…" : w.message}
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
              aria-label={w.send}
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
