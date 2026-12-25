import { actions, languages, statuses, time, type Message } from "./api";
import { Lines } from "./Lines";
import { dayName } from "./words";

/** "reattempt · 2026-12-25 · evening" with names people use. */
export function readable(text: string) {
  return text
    .split(" · ")
    .map((part) =>
      /^\d{4}-\d\d-\d\d$/.test(part)
        ? dayName(part, "en")
        : (actions[part] ?? languages[part] ?? statuses[part] ?? part),
    )
    .join(" · ");
}

/** What the customer agreed to, taken only from recorded events. */
export function Agreement({
  events,
  status,
  language,
}: {
  events: Message[];
  status: string;
  language?: string;
}) {
  const at = events.map((e) => e.role).lastIndexOf("confirmation");
  if (at < 0)
    return (
      <p className="agreement">
        The customer has not confirmed any change in this chat.
      </p>
    );
  const before = (role: string, end: number) => {
    for (let i = end - 1; i >= 0; i--) if (events[i].role === role) return i;
    return -1;
  };
  const reply = before("customer", at);
  const offer = before("agent", reply);
  const asked = before("customer", offer);
  const after = events.slice(at + 1);
  const result = after.find((e) => e.role === "result");
  const later = after.filter((e) => e.role === "customer").length;
  const steps: [string, Message | undefined][] = [
    ["Customer asked", events[asked]],
    ["We proposed", events[offer]],
    ["Customer replied", events[reply]],
    ["Agreed change", events[at]],
    ["TMS answer", result],
  ];
  return (
    <section className="agreement" aria-label="What was agreed">
      <h3>What was agreed</h3>
      <dl>
        {steps.map(([name, event]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              {event ? (
                <>
                  {name === "Agreed change" ? (
                    readable(event.text.replace("Customer confirmed ", ""))
                  ) : name === "TMS answer" ? (
                    event.text
                  ) : (
                    <Lines text={event.text} language={language} />
                  )}{" "}
                  <time dateTime={event.at}>{time(event.at)}</time>
                </>
              ) : (
                "Not recorded"
              )}
            </dd>
          </div>
        ))}
      </dl>
      <p>
        {later > 0 &&
          `The customer wrote ${later} more ${later === 1 ? "message" : "messages"} after this. `}
        If this is not what the customer wanted, take over the case and correct
        it in the TMS. The assistant never books a second attempt.
        {status === "RESOLVED" &&
          " Take over opens once the customer writes again."}
      </p>
    </section>
  );
}
