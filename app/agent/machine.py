import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from app.agent.slots import IST, available_slots
from app.agent.templates import day_name, menu, say
from app.config.brands import DEFAULT, Policy
from app.nlu import rules
from app.nlu.model import Model
from app.tms.contracts import Serviceability

OUTCOMES = {
    "reattempt": "reattempt",
    "address": "address_update",
    "payment-mode": "prepaid",
    "rto": "rto",
    "opt-out": "opt_out",
}


class State(StrEnum):
    AWAITING_INTENT = "AWAITING_INTENT"
    AWAITING_DATE_SLOT = "AWAITING_DATE_SLOT"
    AWAITING_ADDRESS = "AWAITING_ADDRESS"
    AWAITING_PINCODE = "AWAITING_PINCODE"
    AWAITING_CONFIRM = "AWAITING_CONFIRM"
    EXECUTING = "EXECUTING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"
    OPTED_OUT = "OPTED_OUT"
    HANDOFF = "HANDOFF"


class Session(BaseModel):
    policy: Policy = Field(default=DEFAULT, exclude=True)
    key: str = Field(repr=False)
    city: str
    lang: str
    state: State
    human: bool = False
    model_tokens: int = 0
    model_cost_inr: Decimal = Decimal(0)
    missing_preference: bool = False
    replied: bool = False
    reminded: bool = False
    awaiting_interest: bool = False
    action: str | None = None
    fields: dict[str, str] = Field(default_factory=dict, repr=False)
    failures: int = 0
    # Messages in a row that added nothing to the address we asked for.
    no_address: int = 0
    bad_pins: int = 0
    outcome: str | None = None
    identity: str | None = None
    # Only for this message, so the timeline can say why the desk was called.
    asked_person: bool = Field(default=False, exclude=True)

    def text(self, key: str) -> str:
        if not self.policy.unrestricted and key in ("redirect", "finance", "reminder"):
            return menu(
                self.lang, self.policy.allowed_actions, finance=key == "finance"
            )
        return say(self.lang, key)

    def day(self, day: str) -> str:
        return day_name(self.lang, day)

    def restrict(self, policy: Policy):
        self.policy = policy
        self.lang = policy.language(self.lang)

    def unavailable(self) -> str:
        self.select(None)
        self.awaiting_interest = False
        self.state = State.AWAITING_INTENT
        return self.text("redirect") if self.policy.allowed_actions else self.handoff()

    def select(self, action: str | None):
        if self.action != action:
            self.fields = {}
            self.no_address = 0
        self.action = action
        self.failures = 0

    @property
    def went_quiet(self) -> bool:
        """The reminder had no answer, and nobody on the desk has taken the case."""
        return (
            self.state == State.HANDOFF
            and self.outcome == "no_reply"
            and not self.human
        )

    def handoff(self) -> str:
        self.state = State.HANDOFF
        return self.text("handoff")

    def bad_pin(self) -> str:
        self.bad_pins += 1
        self.fields.pop("pincode", None)
        self.state = State.AWAITING_PINCODE
        return self.handoff() if self.bad_pins >= 3 else self.text("pin")

    def proposal(self) -> str:
        self.state = State.AWAITING_CONFIRM
        detail = ""
        if self.action == "reattempt":
            detail = (
                f" · {self.day(self.fields['date'])} · {self.text(self.fields['slot'])}"
            )
        elif self.action == "address":
            detail = " · " + ", ".join(
                self.fields[k]
                for k in ("line1", "landmark", "city", "pincode")
                if self.fields.get(k)
            )
        label = self.text("change" if self.action == "address" else self.action)
        return f"{self.text('confirm')} — {label}{detail}?"

    def complete(self, status: str, error: str | None) -> str:
        if self.action == "opt-out":
            self.state = State.OPTED_OUT
            self.outcome = "opt_out"
            return self.text("stop")
        if status == "pending":
            return self.text("pending")
        if error == "NOT_SERVICEABLE" and self.action == "address":
            return self.bad_pin()
        if status != "confirmed":
            return self.handoff()
        self.state = State.RESOLVED
        self.outcome = OUTCOMES[self.action]
        return self.text("done")

    def schedule(
        self,
        now: datetime,
        day: date | None,
        slot: str | None,
        *,
        confirm=False,
        invalid=False,
    ) -> str | None:
        if not self.policy.permits("reattempt"):
            return self.unavailable()
        self.select("reattempt")
        self.state = State.AWAITING_DATE_SLOT
        if day:
            self.fields["date"] = day.isoformat()
        if slot:
            self.fields["slot"] = slot
        options = available_slots(now)
        chosen = self.fields.get("date")
        selected = self.fields.get("slot")
        if invalid:
            self.fields.clear()
            return self.text("invalid") + " " + ", ".join(map(self.day, options))
        if chosen and chosen not in options:
            self.fields.pop("date", None)
            return self.text("invalid") + " " + ", ".join(map(self.day, options))
        if not chosen:
            return (
                self.text("day" if selected else "ask")
                + " "
                + ", ".join(map(self.day, options))
            )
        if selected not in options[chosen]:
            self.fields.pop("slot", None)
            return (
                self.text("invalid" if selected else "slot")
                + " "
                + ", ".join(self.text(s) for s in options[chosen])
            )
        self.fields["note"] = "Customer confirmed via chat"
        if confirm:
            self.state = State.EXECUTING
            return None
        return self.proposal()

    async def address(
        self, raw: str, check: Callable[[str], Awaitable[Serviceability]]
    ) -> str:
        if not self.policy.permits("address"):
            return self.unavailable()
        self.select("address")
        self.state = State.AWAITING_ADDRESS
        parts = rules.address_parts(raw)
        # Asking the same question again and again helps nobody.
        if parts.items() <= self.fields.items():
            self.no_address += 1
            if self.no_address >= 3:
                return self.handoff()
        else:
            self.no_address = 0
        if not parts:
            if re.fullmatch(r"\d+", raw):
                return self.bad_pin()
            if re.search(r"\d", raw):
                return self.handoff()
            return self.text("address")
        if "line1" in parts:
            # A replacement address never keeps the old landmark, city or PIN.
            self.fields.clear()
            city = rules.named_city(raw)
            if city and city.casefold() != self.city.casefold():
                self.fields["city"] = city
        self.fields.update(parts)
        pin = self.fields.get("pincode")
        if pin and not re.fullmatch("[1-9][0-9]{5}", pin):
            return self.bad_pin()
        # Many people give no landmark. A house number and a PIN are enough.
        if not self.fields.get("line1") or not (self.fields.get("landmark") or pin):
            return self.text("address")
        if not pin:
            self.state = State.AWAITING_PINCODE
            return self.text("pin")
        result = await check(pin)
        if not result.valid or not result.serviceable:
            return self.bad_pin()
        city = result.city or rules.city_for(pin, self.fields.get("city"), self.city)
        if not city:
            # The TMS needs a city, and we would have to guess it. A person can ask.
            return self.handoff()
        self.fields["city"] = city
        return self.proposal()

    def apply_language_fallback(self) -> None:
        if self.missing_preference and not self.replied:
            self.lang = self.policy.language(self.policy.no_signal_language)

    def ask_again(self) -> str | None:
        """Repeat the open question, for example after a change of language."""
        match self.state:
            case State.AWAITING_CONFIRM:
                return self.proposal()
            case State.AWAITING_DATE_SLOT:
                chosen = "slot" if "date" in self.fields else "ask"
                return self.text("day" if "slot" in self.fields else chosen)
            case State.AWAITING_ADDRESS:
                return self.text("address")
            case State.AWAITING_PINCODE:
                return self.text("pin")
            case State.AWAITING_INTENT:
                return self.text("redirect")
        return None

    def on_silence(self) -> str | None:
        """Advance one elapsed reminder interval. Scheduling belongs to the intake worker."""
        if (
            self.replied
            or self.human
            or self.state
            not in (
                State.AWAITING_INTENT,
                State.AWAITING_ADDRESS,
                State.AWAITING_DATE_SLOT,
            )
        ):
            return None
        if self.reminded:
            self.outcome = "no_reply"
            self.state = State.HANDOFF
            return None
        self.apply_language_fallback()
        self.reminded = True
        return self.text("reminder")

    async def fallback(self, raw: str, now: datetime, model: Model) -> str | None:
        usage = await model.classify(raw)
        self.model_tokens += usage.tokens
        self.model_cost_inr += usage.cost_inr
        parsed = usage.prediction
        if not parsed or parsed.intent == "unknown":
            return None
        self.lang = self.policy.language(parsed.language)
        if parsed.intent == "handoff":
            return self.handoff()
        if parsed.intent == "reattempt":
            day, _ = rules.schedule(parsed.date_expression or "", now.date())
            return self.schedule(now, day, parsed.slot)
        return self.simple_proposal(
            "payment-mode" if parsed.intent == "prepaid" else "rto"
        )

    def simple_proposal(self, action: str) -> str:
        if not self.policy.permits(action):
            return self.unavailable()
        self.select(action)
        self.fields = (
            {"mode": "prepaid"}
            if action == "payment-mode"
            else {"reason": "Customer confirmed refusal"}
        )
        return self.proposal()

    async def receive(
        self,
        raw: str,
        now: datetime,
        check: Callable[[str], Awaitable[Serviceability]],
        model: Model | None = None,
    ) -> str | None:
        t = raw.lower().replace("’", "'").strip()
        t = re.sub(r"\b(don|can|won|didn|doesn|isn|wasn|haven)t\b", r"\1't", t)
        t = t.replace("வேணாம்", "வேண்டாம்")
        stop = rules.requests_opt_out(t)
        if stop:
            self.apply_language_fallback()
        self.replied = True
        self.lang = self.policy.language(rules.language(t, self.lang))
        if self.state == State.OPTED_OUT:
            return None
        if stop:
            self.select("opt-out")
            self.state = State.EXECUTING
            return None
        if self.went_quiet:
            # Only silence sent this to the desk, and the customer is back.
            self.outcome = None
            self.state = State.AWAITING_INTENT
        if self.human or self.state == State.HANDOFF:
            return None
        if self.state in (State.RESOLVED, State.CLOSED):
            if rules.confirms(t, self.action):
                return None
            self.asked_person = rules.requests_person(t)
            return self.handoff()
        if self.state == State.EXECUTING:
            return self.text("pending")
        now = now.astimezone(IST)
        if self.state == State.AWAITING_CONFIRM:
            if not self.action or not self.policy.permits(self.action):
                return self.unavailable()
            if rules.confirms(t, self.action):
                if self.action == "reattempt":
                    return self.schedule(now, None, None, confirm=True)
                self.state = State.EXECUTING
                return None
            if rules.NO.fullmatch(t):
                self.select(None)
                self.state = State.AWAITING_INTENT
                return self.text("redirect")
        if rules.requests_person(t):
            self.asked_person = True
            return self.handoff()
        if rules.PAID.search(t):
            return self.handoff()
        if rules.FINANCE.search(t):
            self.awaiting_interest = False
            self.state = State.AWAITING_INTENT
            self.select(None)
            return self.text("finance")
        spoken = rules.without_phone(t)
        phone = spoken != t
        # A mistyped PIN can be as long as a phone number, so say that it is wrong.
        if phone and not (self.state == State.AWAITING_PINCODE and t.isdecimal()):
            t, raw = spoken, rules.without_phone(raw)
        confirming = self.state == State.AWAITING_CONFIRM
        # Read what the customer still wants after ruling options out.
        wanted = rules.drop_rejected(t, confirming=confirming)
        declined = self.awaiting_interest and rules.NO.fullmatch(t)
        self.awaiting_interest = False
        refusal = rules.REFUSAL.search(wanted)
        payment = rules.PAY.search(wanted)
        try:
            timed = any(rules.schedule(t, now.date()))
        except (ValueError, OverflowError):
            timed = True
        address = rules.mentions_address(
            t, self.state in (State.AWAITING_ADDRESS, State.AWAITING_PINCODE)
        )
        if (
            confirming
            and rules.HOLD.search(t)
            and not (refusal or payment or timed or address)
        ):
            self.select(None)
            self.state = State.AWAITING_INTENT
            return self.text("redirect")
        if (
            (refusal and payment)
            or ((refusal or payment) and rules.SCHEDULE.search(wanted))
            or (refusal and timed and rules.DELIVER.search(wanted))
        ):
            self.select(None)
            self.state = State.AWAITING_INTENT
            return self.text("redirect")
        if refusal or declined:
            return self.simple_proposal("rto")
        if payment:
            return self.simple_proposal("payment-mode")
        if address or (
            self.action == "address"
            and (t.isdecimal() or re.match(r"^[a-z]?-?\d+[, ]", t))
        ):
            return await self.address(raw, check)
        if re.search(r"\bnot (?:today|tomorrow)\b", t):
            self.fields.pop("date", None)
        if re.search(r"\bnot (?:\w+ )?(?:morning|afternoon|evening)\b", t):
            self.fields.pop("slot", None)
        try:
            day, slot = rules.schedule(t, now.date())
        except (ValueError, OverflowError):
            return self.schedule(now, None, None, invalid=True)
        if (
            slot
            or rules.SCHEDULE.search(wanted)
            or (rules.DELIVER.search(wanted) and not rules.OFF_TOPIC.search(t))
            or (
                day
                and (
                    not rules.OFF_TOPIC.search(t)
                    or re.search(r"deliver|भेज|डिलीवरी|டெலிவரி|அனுப்ப", t)
                )
            )
        ):
            # A correction needs a fresh proposal, even if it begins with yes.
            confirm = (
                self.state == State.AWAITING_CONFIRM
                and self.action == "reattempt"
                and day is not None
                and day.isoformat() == self.fields.get("date")
                and slot is not None
                and slot == self.fields.get("slot")
                and rules.restates_slot(t)
            )
            return self.schedule(now, day, slot, confirm=confirm)
        if wanted != t and not rules.ABUSE.search(t):
            self.select(None)
            self.state = State.AWAITING_INTENT
            return self.text("redirect")
        if rules.ABUSE.search(t):
            self.select(None)
            self.state = State.CLOSED
            self.outcome = "close_politely"
            return self.text("close")
        if rules.YES.fullmatch(t) and self.state in (
            State.AWAITING_INTENT,
            State.AWAITING_DATE_SLOT,
        ):
            return self.schedule(now, None, None)
        if self.state in (State.AWAITING_ADDRESS, State.AWAITING_PINCODE) and re.search(
            r"\d", t
        ):
            return await self.address(raw, check)
        if phone:
            if self.state == State.AWAITING_ADDRESS:
                return await self.address(raw, check)
            # Only a person can use the number. "Yes" beside it is asked once more.
            self.failures += 1
            if self.state == State.AWAITING_CONFIRM and self.failures < 2:
                return self.proposal()
            return self.handoff()
        if (
            model
            and self.state in (State.AWAITING_INTENT, State.AWAITING_DATE_SLOT)
            and self.action != "address"
            and not rules.OFF_TOPIC.search(t)
            and not rules.NO.fullmatch(t)
        ):
            suggestion = await self.fallback(raw, now, model)
            if suggestion:
                return suggestion
        self.failures += 1
        if self.failures >= 2:
            return self.handoff()
        if self.state == State.AWAITING_CONFIRM:
            self.fields.clear()
            self.state = State.AWAITING_INTENT
        return self.text("redirect")
