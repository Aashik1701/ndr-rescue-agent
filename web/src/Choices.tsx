import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { Detail } from "./api";
import { dayName, words } from "./words";

/**
 * The address exactly as the assistant asked about it, so the card cannot differ
 * from what a yes confirms. Without a clear match the message itself is enough.
 */
function place(s: Detail) {
  const asked = s.events.filter((e) => e.role === "agent").at(-1)?.text ?? "";
  const found = asked.match(/^.+? — .+? · (.+), ([^,]+), ([1-9]\d{5})\?$/s);
  return found && { street: found[1], area: `${found[2]} ${found[3]}` };
}

/** Suggestions fill the message box. Only the customer can send them. */
export function Choices({
  s,
  fill,
}: {
  s: Detail;
  fill: (text: string) => void;
}) {
  const w = words[s.language] ?? words.en;
  const confirming = s.status === "AWAITING_CONFIRM";
  const [wanted, pick] = useState(s.status === "AWAITING_DATE_SLOT");
  const [date, choose] = useState("");
  const days = useRef<HTMLDivElement>(null);
  /** The button that opens the days goes away, so continue on the first day. */
  function openDays() {
    flushSync(() => pick(true));
    days.current?.querySelector("button")?.focus();
  }
  const can = (action: string) => s.can?.includes(action);
  const day = s.options?.find((o) => o.date === date);
  const proposal = confirming ? s.proposal : undefined;
  const booking = proposal?.action === "reattempt";
  // The offered slot can pass while the customer is still deciding.
  const expired =
    booking &&
    !s.options
      ?.find((o) => o.date === proposal?.date)
      ?.slots.some((o) => o.id === proposal?.slot);
  const picking = wanted || expired;
  const moving = proposal?.action === "address";
  const address = moving && place(s);
  const slotName = (id?: string | null) =>
    s.options?.flatMap((o) => o.slots).find((o) => o.id === id)?.text ?? id;
  return (
    <div className="choices">
      {booking && proposal?.date && (
        <p className="proposal">
          <small>{expired ? w.expired : w.check}</small>
          <strong className={expired ? "expired" : ""}>
            {dayName(proposal.date, s.language)} · {slotName(proposal.slot)}{" "}
            (IST)
          </strong>
        </p>
      )}
      {address && (
        <p className="proposal">
          <small>{w.check}</small>
          <strong>{address.street}</strong>
          <strong>{address.area}</strong>
        </p>
      )}
      {picking && !!s.options?.length && (
        <div className="suggestions" role="group" aria-label={w.day} ref={days}>
          <small>{day ? w.slot : w.day} · IST</small>
          {s.options.map((o) => (
            <button
              key={o.date}
              type="button"
              aria-pressed={o.date === date}
              onClick={() => choose(o.date === date ? "" : o.date)}
            >
              {dayName(o.date, s.language, true)}
            </button>
          ))}
        </div>
      )}
      {picking && day && (
        <div className="suggestions" role="group" aria-label={w.slot}>
          {day.slots.map((slot) => (
            <button
              key={slot.id}
              type="button"
              onClick={() => fill(`${day.text} ${slot.text}`)}
            >
              {slot.text}
            </button>
          ))}
        </div>
      )}
      <div className="suggestions" role="group" aria-label={w.replies}>
        {confirming ? (
          <>
            {booking && !picking && (
              <button type="button" onClick={openDays}>
                {w.change}
              </button>
            )}
            {moving && (
              <button type="button" onClick={() => fill(w.address)}>
                {w.address}
              </button>
            )}
            {(expired ? [w.no] : [w.yes, w.no]).map((word) => (
              <button key={word} type="button" onClick={() => fill(word)}>
                {word}
              </button>
            ))}
          </>
        ) : (
          <>
            {!picking && can("reattempt") && !!s.options?.length && (
              <button type="button" onClick={openDays}>
                {w.time}
              </button>
            )}
            {can("address") && s.status !== "AWAITING_ADDRESS" && (
              <button type="button" onClick={() => fill(w.address)}>
                {w.address}
              </button>
            )}
            {can("payment-mode") && (
              <button type="button" onClick={() => fill(w.pay)}>
                {w.pay}
              </button>
            )}
            {can("rto") && (
              <button type="button" onClick={() => fill(w.refuse)}>
                {w.refuse}
              </button>
            )}
          </>
        )}
        <button type="button" onClick={() => fill(w.help)}>
          {w.help}
        </button>
      </div>
    </div>
  );
}
