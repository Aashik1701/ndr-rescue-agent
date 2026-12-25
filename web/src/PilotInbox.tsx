import { useEffect } from "react";
import { Missing } from "./Entry";
import { Lines } from "./Lines";
import { request, useFeed } from "./api";

type Letter = { id: number; text: string; delivered: boolean };

export function useReceipt(
  url: string,
  id?: number,
  delivered?: boolean,
  chat = false,
) {
  useEffect(() => {
    if (!id) return;
    const ctl = new AbortController();
    let visible = false;
    let opened = false;
    let received = delivered;
    let timer: number;
    async function record() {
      if (ctl.signal.aborted) return;
      const stage =
        visible && document.visibilityState === "visible"
          ? "opened"
          : "delivered";
      if (opened || (stage === "delivered" && received)) return;
      try {
        await request(
          url + "/receipt",
          undefined,
          { opening_id: id, stage },
          AbortSignal.any([ctl.signal, AbortSignal.timeout(10000)]),
        );
        received = true;
        if (stage === "opened") opened = true;
      } catch {
        if (!ctl.signal.aborted) timer = window.setTimeout(record, 4000);
      }
    }
    const article = chat
      ? document.querySelector(`article[data-message="${id}"]`)
      : null;
    if (chat && !article) return;
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) void record();
    });
    if (article) observer.observe(article);
    void record();
    document.addEventListener("visibilitychange", record);
    return () => {
      ctl.abort();
      clearTimeout(timer);
      observer.disconnect();
      document.removeEventListener("visibilitychange", record);
    };
  }, [url, id, delivered, chat]);
}

export function PilotInbox({ id }: { id: string }) {
  const url = "/api/chat/" + id;
  const { data, error, missing } = useFeed<{ message: Letter | null }>(
    url + "/inbox",
  );
  const message = error ? null : data?.message;
  useReceipt(url, message?.id, message?.delivered);
  if (missing) return <Missing chat />;
  return (
    <div className="pilot-inbox">
      <h1>Dellivery · Simulated inbox</h1>
      {message ? (
        <>
          <article>
            <Lines text={message.text} />
          </article>
          <a href={"/chat/" + id}>Open customer chat →</a>
        </>
      ) : (
        <p role="status">{error || "Waiting for dispatch…"}</p>
      )}
      <p>Sandbox only. No external notification is sent.</p>
    </div>
  );
}
