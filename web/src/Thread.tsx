import { useEffect, useState, useRef, useLayoutEffect } from "react";
import {
  base,
  day,
  Failure,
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
import { Source } from "./Source";
import { Privacy, useDetails } from "./Privacy";
import { reason } from "./Queue";
import { current, load, save, type Draft } from "./drafts";
import { Lines } from "./Lines";
import { names, tags, voice, words } from "./words";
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
  resume: "Customer came back",
  opt_out: "Opted out",
  recovery: "Recovery",
  review: "Reviewed",
  retention: "Data deleted",
  reveal: "Personal details shown",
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
  language,
  label = "Messages",
  children,
}: {
  events: Message[];
  empty?: string;
  locale?: string;
  language?: string;
  label?: string;
  ops: boolean;
  timeline: boolean;
  status: string;
  children?: React.ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !follow.current) return;
    el.scrollTop = timeline ? 0 : el.scrollHeight;
    // On a very low screen the page scrolls, not this box.
    if (!timeline && getComputedStyle(el).overflowY === "visible")
      el.lastElementChild?.scrollIntoView({ block: "nearest" });
  }, [events.at(-1)?.id]);
  // Parts around the messages can load later and take space from them.
  useEffect(() => {
    const el = ref.current;
    if (!el || timeline) return;
    const watch = new ResizeObserver(() => {
      if (follow.current) el.scrollTop = el.scrollHeight;
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [timeline]);
  let shown = "";
  return (
    <div
      className={"history " + (timeline ? "audit" : "")}
      tabIndex={0}
      aria-label={timeline ? "Shipment history" : label}
      role="log"
      ref={ref}
      onScroll={(e) => {
        const el = e.currentTarget;
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
      }}
    >
      {children}
      {timeline && <Agreement {...{ events, status, language }} />}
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
                lang={speakers[e.role] ? voice(e.text, language) : undefined}
                className={(e.role === "customer") !== ops ? "mine" : ""}
              >
                {(ops || timeline) && (
                  <b lang="en-IN">
                    {speakers[e.role] ||
                      steps[e.role] ||
                      e.role.replaceAll("_", " ")}
                    {e.actor && <span className="actor"> by {e.actor}</span>}
                  </b>
                )}
                {speakers[e.role] ? (
                  <Lines text={e.text} language={language} />
                ) : (
                  <TimelineText event={e} />
                )}
                <time dateTime={e.at} lang="en-IN">
                  {time(e.at, timeline)}
                </time>
              </article>
            </div>
          );
        })}
      {!events.some((e) => timeline || speakers[e.role]) && <p>{empty}</p>}
    </div>
  );
}
/** Moving a colleague's case is allowed for a lead, but never by accident. */
function Ask({ s, yes, no }: { s: Detail; yes: () => void; no: () => void }) {
  const wrote = s.events
    .filter((e) => e.role === "desk" && e.actor === s.owner)
    .at(-1);
  return (
    <div
      className="ask"
      role="group"
      aria-label={`Take this conversation from ${s.owner}`}
      onKeyDown={(e) => e.key === "Escape" && no()}
    >
      <p>
        <strong>{s.owner} is handling this conversation.</strong>{" "}
        {wrote
          ? `Their last reply was at ${time(wrote.at)}, ${day(wrote.at, "en-IN", false)}.`
          : "They have not replied yet."}{" "}
        If you take it, they cannot reply any more and may have a message half
        written. The customer is not told. The move is recorded.
      </p>
      <button autoFocus onClick={no}>
        Leave it with {s.owner}
      </button>
      <button className="primary" onClick={yes}>
        Take it from {s.owner}
      </button>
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
  const { data, error, missing, refresh } = useFeed<Detail>(url, token);
  const details = useDetails(data, url, token);
  const s = details.shown;
  useReceipt(
    url,
    token ? undefined : s?.receipt_id,
    s?.receipt_delivered,
    true,
  );
  const [timeline, view] = useState(false);
  const [draft, update] = useState(() => load(url));
  const text = draft?.text ?? "";
  function keep(next: Draft) {
    save(url, next);
    update(next);
    return next;
  }
  const edit = (value: string) =>
    keep({ text: value, submission: crypto.randomUUID() });
  const input = useRef<HTMLInputElement>(null);
  const header = useRef<HTMLElement>(null);
  const section = useRef<HTMLElement>(null);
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
    // After an opt-out there is no box to write in. The answer is in the messages.
    (
      (!release && input.current) ||
      control.current ||
      section.current?.querySelector<HTMLElement>(".history")
    )?.focus();
  }, [busy]);
  // Safari on iPhone does not move the reply box when a phone is turned with the
  // keyboard open, so the keyboard covers it until the next letter.
  useEffect(() => {
    const view = window.visualViewport;
    if (!view) return;
    let timer = 0;
    const show = () => {
      clearTimeout(timer);
      timer = window.setTimeout(() => {
        const box = input.current;
        if (!box || document.activeElement !== box) return;
        const { top, bottom } = box.getBoundingClientRect();
        if (top < view.offsetTop || bottom > view.offsetTop + view.height)
          box.scrollIntoView({ block: "center" });
      }, 250);
    };
    view.addEventListener("resize", show);
    return () => {
      clearTimeout(timer);
      view.removeEventListener("resize", show);
    };
  }, []);
  // The message arrived but its answer was lost. The chat already shows it, so do
  // not ask for it again. Nothing may be sent after an opt-out or a deletion.
  const arrived =
    draft?.after !== undefined &&
    s?.events.some(
      (e) =>
        e.role === (token ? "desk" : "customer") &&
        (!token || e.actor === operator?.name) &&
        e.id > draft.after! &&
        (token
          ? e.submission === draft.submission
          : e.text.trim() === draft.text.trim()),
    );
  const over = missing || s?.cleared || s?.purged || s?.status === "OPTED_OUT";
  useEffect(() => {
    if (busy || !text || !(arrived || over)) return;
    edit("");
    fail("");
    if (token && over)
      tell(
        "Your unsent reply was discarded. This customer cannot be written to.",
      );
  }, [token, busy, text, arrived, over]);
  // Tell the person who lost the case. Their reply box closes without a click.
  const held = useRef("");
  const holder = s?.owner ?? "";
  useEffect(() => {
    const before = held.current;
    held.current = holder;
    if (!token || !operator || before !== operator.name || !holder) return;
    if (holder !== before) tell(`${holder} took this conversation from you.`);
  }, [token, operator, holder]);
  // The answer was lost, but the case shows that the button worked.
  const tried = useRef("");
  const settled =
    tried.current === "take"
      ? s?.status === "HUMAN" && holder === operator?.name
      : tried.current === "release" && !!s && !holder && s.status !== "HUMAN";
  useEffect(() => {
    if (failure && settled) fail("");
  }, [failure, settled]);
  // The colleague named in the question. It closes if someone else gets the case.
  const [asking, ask] = useState("");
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
    ask("");
    tried.current = action;
    const sent =
      draft && (!token || action === "reply")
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
              holder: s?.owner ?? null,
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
      const why = e instanceof Error ? e.message : "The request failed.";
      // Sending refused text again cannot help. It has to change first.
      const refused = e instanceof Failure && e.status === 409;
      fail(
        !token || action !== "reply"
          ? why
          : why +
              (refused
                ? " Your reply was not sent."
                : " Draft saved. Retry with Send."),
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
    <section ref={section} className={token ? "thread" : "thread chat"}>
      <header ref={header} tabIndex={-1}>
        {token ? (
          <button className="back" onClick={back}>
            ‹ Inbox
          </button>
        ) : (
          <Logo />
        )}
        <div>
          {token ? <h2>{s.brand}</h2> : <h1 lang="en-IN">Dellivery</h1>}
          <small lang="en-IN">{token ? s.awb : s.brand + " · " + s.awb}</small>
        </div>
        {token ? (
          <>
            {details.open && !stopped && s.opening_id && (
              <a
                href={"/inbox/" + s.id}
                target="_blank"
                rel="noopener noreferrer"
              >
                Pilot inbox ↗
              </a>
            )}
            {details.open && (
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
                aria-expanded={human && other ? asking === s.owner : undefined}
                onClick={() =>
                  human && other
                    ? ask(s.owner!)
                    : send(mine ? "release" : "take")
                }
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
            <em className={s.stage ?? s.status}>
              {human && s.owner
                ? "With " + s.owner
                : statuses[s.stage ?? s.status]}
            </em>
            {reasons[s.reason]} · {languages[s.language]}
            {s.outcome &&
              s.outcome !== "no_reply" &&
              " · " + s.outcome.replaceAll("_", " ")}
            {s.remote_opt_out && " · TMS opt-out " + s.remote_opt_out}
            {s.remote_opt_out === "rejected" &&
              " · Review in TMS. Keep messaging blocked."}
          </div>
          {asking && asking === s.owner && !busy && (
            <Ask
              s={s}
              yes={() => void send("take")}
              no={() => {
                ask("");
                control.current?.focus();
              }}
            />
          )}
          <Privacy details={details} lead={lead} />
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
        <div className="sandbox">
          <span lang="en-IN">{s.demo ? "Demo chat" : "Sandbox chat"}</span>
          {!stopped && " · " + w.stop}
          {s.demo && (
            <small lang="en-IN">
              This parcel is made up and kept apart, so it is not on the
              operations desk. <Source />
            </small>
          )}
        </div>
      )}
      <History
        key={String(timeline)}
        events={s.events}
        ops={!!token}
        timeline={timeline}
        status={s.status}
        language={s.language}
        label={token ? undefined : w.message}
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
      {/* These boxes always exist, so a screen reader hears text added to them. */}
      {!token && (
        <div role="status">
          {state && <div className="state-line">{state}</div>}
        </div>
      )}
      {!token && open && !text && !busy && (
        <Choices key={s.status + s.events.at(-1)?.id} s={s} fill={suggest} />
      )}
      <div role="status">
        {(busy || notice) && (
          <div className="feedback">{busy ? w.sending : notice}</div>
        )}
      </div>
      {(failure || error) && (
        <div role="alert" className="feedback">
          {token
            ? failure || error
            : failure && draft?.text
              ? w.failed
              : w.offline}{" "}
          {/* The kept message goes with Send, so offer only that. */}
          {error && (token || !failure || !draft?.text) && (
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
              ? "Messaging stopped. An opt-out covers every parcel on that phone number"
              : closed
                ? s.status === "RESOLVED"
                  ? "Resolved · If the customer writes again, the case opens for takeover"
                  : statuses[s.status]
                : s.stage === "NOT_CONTACTED" || s.stage === "NO_REPLY"
                  ? (s.stage === "NO_REPLY"
                      ? "The customer has not replied"
                      : "The customer has not opened the greeting yet") +
                    " · The assistant answers if they write"
                  : s.status === "HANDOFF"
                    ? agent
                      ? "The customer is waiting for a person · Take over to reply"
                      : "Waiting for a team member"
                    : human
                      ? `${s.owner ?? "The desk"} is handling this conversation`
                      : agent
                        ? "Assistant active · Take over to reply. The assistant then stops, and any change the customer has not agreed to is dropped."
                        : "Assistant active · Read only"}
            {token && agent && text && (
              <div className="unsent">
                <strong>Your unsent reply</strong>
                <p>{text}</p>
                <button onClick={() => edit("")}>Discard</button>
              </div>
            )}
          </footer>
        ) : (
          <form
            className={hint || token ? "hinted" : ""}
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim() && !busy) void send("reply");
            }}
          >
            {hint && <small id="hint">{w.format}</small>}
            {token && (
              <small id="hint">
                You have this conversation. The assistant is paused until you
                hand back.
              </small>
            )}
            <input
              ref={input}
              aria-label={w.message}
              aria-describedby={hint || token ? "hint" : undefined}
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
