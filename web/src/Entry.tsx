import { useEffect, useRef, useState } from "react";
import { base, ended, Failure, request, time, type Operator } from "./api";
import { signedIn } from "./drafts";
import { Logo } from "./Logo";
import { Source } from "./Source";
import { names, tags } from "./words";

const id = "[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}";
const linkPattern = new RegExp(
  `(?:^|/(?:chat|inbox)/)(${id})/?(?:[?#].*)?$`,
  "i",
);

type Status = { ready: boolean; message: string; at: string };

async function checkHealth(): Promise<Status> {
  let ready = false;
  let message = "The service is not available right now";
  try {
    const response = await fetch("/api/health", {
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    if (response.ok && (await response.json()).status === "ready") {
      ready = true;
      message = "API and database connected";
    }
  } catch {
    message = "Cannot reach the service";
  }
  return { ready, message, at: time(new Date().toISOString(), true) + " IST" };
}

function Health() {
  const [status, setStatus] = useState<Status>();
  const [busy, setBusy] = useState(true);
  async function refresh() {
    setBusy(true);
    setStatus(await checkHealth());
    setBusy(false);
  }
  useEffect(() => void refresh(), []);
  return (
    <section aria-label="Service health">
      <div role="status" aria-live="polite">
        <strong className={busy ? "" : status?.ready ? "ready" : "unavailable"}>
          {busy ? "Checking connection…" : status?.message}
        </strong>
        {status && <small>Last checked at {status.at}</small>}
      </div>
      <button disabled={busy} onClick={refresh}>
        {busy ? "Checking…" : "Check again"}
      </button>
    </section>
  );
}

function signInError(e: unknown) {
  const status = e instanceof Failure ? e.status : 0;
  if (status === 401)
    return "This token was not accepted. Copy all of it and try again, or ask your desk lead for a new one.";
  if (status) return "The service is not available right now. Try again soon.";
  return "Cannot reach the service. Check your connection and try again.";
}

const situations: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Nobody home",
  ADDRESS_ISSUE: "Wrong address",
  COD_NOT_READY: "Cash not ready",
  CUSTOMER_REFUSED: "Parcel refused",
};
/** A visitor has no delivery message, so make them a chat of their own. */
function Demo() {
  const [open, offer] = useState(false);
  const [reason, choose] = useState("CUSTOMER_NOT_REACHABLE");
  const [language, speak] = useState("en");
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  useEffect(() => {
    request<{ open: boolean }>("/api/demo")
      .then((d) => offer(d.open))
      .catch(() => {});
    // Back from the chat may show this page as it was left.
    const shown = () => wait(false);
    addEventListener("pageshow", shown);
    return () => removeEventListener("pageshow", shown);
  }, []);
  if (!open) return null;
  async function begin() {
    if (busy) return;
    wait(true);
    fail("");
    try {
      const made = await request<{ conversation_id: string }>(
        "/api/demo",
        undefined,
        { reason, language },
        AbortSignal.timeout(40000),
      );
      location.assign("/chat/" + made.conversation_id);
    } catch (e) {
      wait(false);
      fail(e instanceof Error ? e.message : "Please try again.");
    }
  }
  return (
    <section className="try" aria-labelledby="try">
      <h2 id="try">Try a demo chat</h2>
      <p>
        No link or sign-in needed. You are the customer. You get a made-up
        parcel of your own, kept apart, so it does not appear under Operations.
      </p>
      <div>
        <label>
          Why delivery failed
          <select
            value={reason}
            disabled={busy}
            onChange={(e) => choose(e.target.value)}
          >
            {Object.entries(situations).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Chat language
          <select
            value={language}
            disabled={busy}
            onChange={(e) => speak(e.target.value)}
          >
            {Object.entries(names).map(([value, label]) => (
              <option key={value} value={value} lang={tags[value]}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <button className="primary" aria-disabled={busy} onClick={begin}>
        {busy ? "Making your parcel…" : "Start a demo chat →"}
      </button>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}

function Login() {
  const [ops, choose] = useState(location.pathname === "/ops");
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  // The box is disabled while signing in, so wait until it works again.
  useEffect(() => {
    if (error && !busy) input.current?.focus();
  }, [error, busy]);

  async function submit(value: string) {
    fail("");
    if (!value) {
      fail(ops ? "Enter your desk token." : "Paste your chat link first.");
      return;
    }
    if (!ops) {
      const match = value.match(linkPattern);
      if (match) location.assign("/chat/" + match[1]);
      else
        fail(
          "This link is not complete. Copy the whole link from your delivery message and paste it again.",
        );
      return;
    }
    wait(true);
    try {
      const { operator } = await request<{ operator: Operator }>(
        base,
        value,
        undefined,
        AbortSignal.timeout(10000),
      );
      signedIn(operator.name);
      sessionStorage.removeItem(ended);
      sessionStorage.setItem("ops", value);
      // Keep the case or list that this address asked for.
      location.replace(
        "/ops" + (location.pathname === "/ops" ? location.search : ""),
      );
    } catch (e) {
      wait(false);
      fail(signInError(e));
    }
  }

  return (
    <>
      <div className="tabs" role="group" aria-label="I want to open">
        {["Customer chat", "Operations"].map((name, i) => (
          <button
            disabled={busy}
            key={name}
            aria-pressed={!!i === ops}
            onClick={() => {
              choose(!!i);
              fail("");
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {!ops && <Demo />}
      <h2>{ops ? "Open the rescue desk" : "Find your conversation"}</h2>
      <p>
        {ops
          ? "For the delivery team. See every case, and take over a chat when a customer needs a person."
          : "For customers. Choose a new time, correct your address, pay online or return the order."}
      </p>
      {ops && sessionStorage.getItem(ended) && (
        <p className="ended" role="status">
          <strong>Your desk session ended.</strong> Sign in again to continue
          where you were. If you had an unsent reply, it is kept in this tab.
        </p>
      )}
      <form
        key={String(ops)}
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (!busy) void submit((input.current?.value ?? "").trim());
        }}
      >
        <label>
          {ops ? "Desk token" : "Chat link or conversation ID"}
          <input
            ref={input}
            required
            readOnly={busy}
            type={ops ? "password" : "text"}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            name="access"
            aria-invalid={!!error}
            aria-describedby={error ? "problem about" : "about"}
            placeholder={ops ? "Enter access token" : "Paste link here"}
          />
        </label>
        <small id="about">
          {ops
            ? "Your personal sign-in code from the desk lead. It stays in this tab until you sign out or close it."
            : "The private link in your delivery message. Anyone who has it can open your chat, so do not share it."}
        </small>
        {error && (
          <p role="alert" id="problem">
            {error}
          </p>
        )}
        <button aria-disabled={busy} className="primary">
          {busy
            ? "Signing in…"
            : ops
              ? "Open rescue desk →"
              : "Open customer chat →"}
        </button>
      </form>
      {ops && (
        <p className="demo">
          No token? The desk can answer customers, so it stays private. You can
          try the other side under <b>Customer chat</b>. Those demo chats are
          kept apart and are not on this desk.
        </p>
      )}
    </>
  );
}

export function Entry() {
  return (
    <div className="login">
      <div className="intro">
        <div className="wordmark">
          <Logo />
          Dellivery <span>Sandbox</span>
        </div>
        <h1>NDR Rescue</h1>
        <p>
          When a cash-on-delivery parcel cannot be delivered, we ask the
          customer what to do next and pass the answer to the delivery team.
        </p>
        <p className="limits">
          Test data only. No real messages are sent and no parcels move.
        </p>
        <Source />
        <svg viewBox="0 0 350 142" className="route" aria-hidden="true">
          <g fill="none" stroke="#67ad9d" strokeWidth="1.2">
            <path
              d="M0 46h85l40-40h122l39 39h64M0 99h116l32 32h135l32-32h35M45 0v142M192 0v142M0 71h350M260 0v142M106 0v142"
              opacity=".32"
            />
            <path
              d="M45 71v28h61V45h86v54h68V71h46"
              stroke="#92ebc5"
              strokeWidth="3"
              strokeDasharray="6 5"
            />
          </g>
          <circle cx="45" cy="71" r="9" fill="#ffbd75" />
          <path
            fill="#92ebc5"
            d="M306 72s-22-22-22-35a22 22 0 0 1 44 0q0 13-22 35"
          />
          <circle cx="306" cy="37" r="9" fill="#073e3b" />
        </svg>
        <p>
          {Object.entries(names).map(([code, name], i) => (
            <span key={code} lang={tags[code]}>
              {(i ? " · " : "") + name}
            </span>
          ))}
        </p>
      </div>
      <div className="entry">
        <Login />
        <Health />
      </div>
      <footer>
        <Source />
      </footer>
    </div>
  );
}

/** One answer for every link that does not open, so nobody learns which links exist. */
export function Missing({ chat = false }: { chat?: boolean }) {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    document.title =
      (chat ? "Chat not found" : "Page not found") + " · Dellivery";
    title.current?.focus();
  }, [chat]);
  return (
    <div className="missing">
      <Logo />
      <h1 ref={title} tabIndex={-1}>
        {chat ? "We cannot open this chat" : "Page not found"}
      </h1>
      <p>
        {chat
          ? "The link may be incomplete, or it may no longer work. Open the newest delivery message you received and use the whole link."
          : "Check the address, or start again from the first page."}
      </p>
      <a className="primary" href="/">
        {chat ? "Enter another link" : "Go to the first page"}
      </a>
      <Source />
    </div>
  );
}
