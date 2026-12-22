import { createRoot } from "react-dom/client";
import { PilotInbox } from "./PilotInbox";
import { Desk } from "./Desk";
import { Thread, Logo } from "./Thread";
import { request, base } from "./api";

import { useState } from "react";
import "./style.css";

type HealthCheck = {
  message: string;
  ready: boolean;
  checkedAt: string;
};

async function checkHealth(): Promise<HealthCheck> {
  let ready = false;
  let message = "Service unavailable";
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
    message = "Cannot reach the API";
  }
  return { ready, message, checkedAt: new Date().toLocaleTimeString() };
}

function Health({ initial }: { initial: HealthCheck }) {
  const [status, setStatus] = useState(initial);
  const [busy, setBusy] = useState(false);
  async function refresh() {
    setBusy(true);
    setStatus(await checkHealth());
    setBusy(false);
  }

  return (
    <>
      <div className="intro">
        <div className="wordmark">
          <Logo />
          Dellivery <span>Sandbox</span>
        </div>
        <h1>NDR Rescue</h1>
        <p>
          Give a missed delivery another chance. Update an address, choose a new
          slot or get help from the delivery team.
        </p>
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
        <p>English · Hinglish · हिन्दी · தமிழ்</p>
      </div>
      <div className="entry">
        <Login />
        <section aria-label="Service health">
          <div role="status" aria-live="polite">
            <strong className={status.ready ? "ready" : "unavailable"}>
              {busy ? "Checking connection…" : status.message}
            </strong>
            <small>Last checked at {status.checkedAt}</small>
          </div>
          <button disabled={busy} onClick={refresh}>
            {busy ? "Checking…" : "Check again"}
          </button>
        </section>
      </div>
    </>
  );
}

function Login() {
  const [ops, choose] = useState(location.pathname === "/ops");
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  return (
    <>
      <div className="tabs">
        {["Customer chat", "Operations"].map((v, i) => (
          <button
            disabled={busy}
            key={v}
            aria-pressed={!!i === ops}
            onClick={() => {
              choose(!!i);
              fail("");
            }}
          >
            {v}
          </button>
        ))}
      </div>
      <h2>{ops ? "Open the rescue desk" : "Find your conversation"}</h2>
      <p>
        {ops
          ? "Sign in to view shipments and take over conversations."
          : "Paste your private chat link. In the sandbox, select a shipment in Operations and choose Pilot inbox to simulate receiving the message."}
      </p>
      <form
        key={String(ops)}
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy) return;
          const value = String(
            new FormData(e.currentTarget).get("access"),
          ).trim();
          if (!ops) {
            const match = value.match(
              /(?:^|\/chat\/)([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$/i,
            );
            if (!match) {
              fail("Enter a chat link or conversation ID.");
              return;
            }
            location.assign("/chat/" + match[1]);
            return;
          }
          wait(true);
          fail("");
          try {
            await request(base, value, undefined, AbortSignal.timeout(10000));
            sessionStorage.setItem("ops", value);
            location.replace("/ops");
          } catch {
            wait(false);
            fail("Could not sign in. Check your connection and desk token.");
          }
        }}
      >
        <label>
          {ops ? "Desk token" : "Chat link or conversation ID"}
          <input
            required
            type={ops ? "password" : "text"}
            autoComplete="off"
            name="access"
            placeholder={ops ? "Enter access token" : "Paste link here"}
          />
        </label>
        <button disabled={busy} className="primary">
          {busy
            ? "Signing in…"
            : ops
              ? "Open rescue desk →"
              : "Open customer chat →"}
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
    </>
  );
}
const app = createRoot(document.getElementById("root")!);
const token = sessionStorage.getItem("ops");
if (location.pathname.startsWith("/inbox/"))
  app.render(<PilotInbox id={location.pathname.split("/")[2]} />);
else if (location.pathname.startsWith("/chat/"))
  app.render(<Thread id={location.pathname.split("/")[2]} />);
else if (token && location.pathname === "/ops")
  app.render(<Desk token={token} />);
else {
  app.render(<p role="status">Checking service…</p>);
  void checkHealth().then((initial) =>
    app.render(
      <div className="login">
        <Health initial={initial} />
      </div>,
    ),
  );
}
