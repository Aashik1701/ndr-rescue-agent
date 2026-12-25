from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,100}$")]
Pin = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{5}$")]
Slot = Literal["morning", "afternoon", "evening"]


class Customer(BaseModel):
    name: str = Field(repr=False)
    phone: str = Field(repr=False)
    preferred_language: str | None


class Address(BaseModel):
    line1: str = Field(repr=False)
    city: str
    pincode: str = Field(repr=False)
    landmark: str | None = Field(default=None, repr=False)


class Ndr(BaseModel):
    ndr_id: Identifier
    awb: Identifier
    brand: str
    reason_code: str
    attempted_at: datetime
    customer: Customer
    address: Address
    payment_mode: str
    status: str | None = None


class Page(BaseModel):
    data: list[Ndr]
    next_page: int | None = Field(gt=0, strict=True)


class Serviceability(BaseModel):
    pincode: str = Field(repr=False)
    valid: bool = Field(strict=True)
    serviceable: bool = Field(strict=True)
    city: str | None = None


class Attempt(BaseModel):
    date: date
    slot: Slot


class Shipment(BaseModel):
    awb: Identifier
    status: str
    address: Address
    payment_mode: str
    opted_out: bool = Field(strict=True)
    next_attempt: Attempt | None

    def matches_booking(self, body: dict) -> bool:
        return (
            self.status == "REATTEMPT_SCHEDULED"
            and self.next_attempt is not None
            and self.next_attempt.date.isoformat() == body["date"]
            and self.next_attempt.slot == body["slot"]
        )


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Reattempt(Payload):
    date: date
    slot: Slot
    note: str


class AddressChange(Payload):
    line1: str = Field(min_length=1, repr=False)
    # The TMS accepts an address without one.
    landmark: str | None = Field(default=None, min_length=1, repr=False)
    city: str = Field(min_length=1)
    pincode: Pin = Field(repr=False)


class Prepaid(Payload):
    mode: Literal["prepaid"] = "prepaid"


class Return(Payload):
    reason: str = Field(min_length=1)


class OptOut(Payload):
    pass


PAYLOADS: dict[str, type[Payload]] = {
    "reattempt": Reattempt,
    "address": AddressChange,
    "payment-mode": Prepaid,
    "rto": Return,
    "opt-out": OptOut,
}
