import { useState } from "react";
import { createRoot } from "react-dom/client";

async function checkHealth(): Promise<string> {
  try {
    const response = await fetch("/api/health", {cache: "no-store"});
    if (response.ok && (await response.json()).status === "ready") {
      return "API and database connected";
    }
  } catch {
    return "Cannot reach the API";
  }
  return "Service unavailable";
}

function Health({initial}: {initial: string}) {
  const [status, setStatus] = useState(initial);
  const [busy, setBusy] = useState(false);
  async function refresh() {
    setBusy(true);
    setStatus(await checkHealth());
    setBusy(false);
  }
  return <>
    <h1>Dellivery NDR Rescue</h1>
    <p role="status">{status}</p>
    <button disabled={busy} onClick={refresh}>Check again</button>
  </>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing root");
const app = createRoot(root);
app.render(<p role="status">Checking service…</p>);
void checkHealth().then(initial => app.render(<Health initial={initial} />));
