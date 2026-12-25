import { createRoot } from "react-dom/client";
import { Crash } from "./Crash";
import { Desk } from "./Desk";
import { Entry, Missing } from "./Entry";
import { PilotInbox } from "./PilotInbox";
import { Thread } from "./Thread";
import { keepFocus } from "./focus";
import "./style.css";

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

function page() {
  const [, area, id] = location.pathname.split("/");
  if (area === "chat" || area === "inbox") {
    if (!uuid.test(id ?? "")) return <Missing chat />;
    return area === "chat" ? <Thread id={id} /> : <PilotInbox id={id} />;
  }
  if (location.pathname === "/ops") {
    const token = sessionStorage.getItem("ops");
    return token ? <Desk token={token} /> : <Entry />;
  }
  return location.pathname === "/" ? <Entry /> : <Missing />;
}

const root = document.getElementById("root")!;
keepFocus(root);
createRoot(root).render(<Crash>{page()}</Crash>);
