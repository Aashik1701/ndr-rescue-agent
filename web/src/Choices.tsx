import { useState } from "react";
import type { Detail } from "./api";
import { dayName, words } from "./words";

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
  const [picking, pick] = useState(s.status === "AWAITING_DATE_SLOT");
  const [date, choose] = useState("");
  const can = (action: string) => s.can?.includes(action);
  const day = s.options?.find((o) => o.date === date);
  const proposal = confirming ? s.proposal : undefined;
  const booking = proposal?.action === "reattempt";
  const slotName = (id?: string | null) =>
    s.options?.flatMap((o) => o.slots).find((o) => o.id === id)?.text ?? id;
  return (
    <div className="choices">
      {booking && proposal?.date && (
        <p className="proposal">
          <small>{w.check}</small>
          <strong>
            {dayName(proposal.date, s.language)} · {slotName(proposal.slot)}
          </strong>
        </p>
      )}
      {picking && !!s.options?.length && (
        <div className="suggestions" role="group" aria-label={w.day}>
          <small>{date ? w.slot : w.day}</small>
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
              onClick={() => fill(`${day.date} ${slot.text}`)}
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
              <button type="button" onClick={() => pick(true)}>
                {w.change}
              </button>
            )}
            {[w.yes, w.no].map((word) => (
              <button key={word} type="button" onClick={() => fill(word)}>
                {word}
              </button>
            ))}
          </>
        ) : (
          <>
            {!picking && can("reattempt") && !!s.options?.length && (
              <button type="button" onClick={() => pick(true)}>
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
