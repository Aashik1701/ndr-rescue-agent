"""Operators sign in with their own token. Only SHA-256 digests are configured."""

import hashlib
import hmac
import os
import re
import secrets
import sys
from dataclasses import dataclass
from functools import lru_cache

ROLES = ("viewer", "agent", "lead")
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")


@dataclass(frozen=True)
class Operator:
    name: str
    role: str

    def can(self, role: str) -> bool:
        return ROLES.index(self.role) >= ROLES.index(role)


# One token for everybody. Actions cannot be traced to a person.
SHARED = Operator("shared", "lead")


@lru_cache(maxsize=8)
def parse(raw: str) -> tuple[tuple[str, Operator], ...]:
    entries, roles = {}, {}
    for item in filter(None, (part.strip() for part in raw.split(","))):
        name, _, rest = item.partition(":")
        role, _, digest = rest.partition(":")
        if (
            not _NAME.fullmatch(name)
            or name == SHARED.name
            or role not in ROLES
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or digest in entries
            or roles.setdefault(name, role) != role
        ):
            # Never echo the entry. A plain token may have been pasted by mistake.
            raise ValueError("OPS_OPERATORS must list name:role:sha256 entries")
        entries[digest] = Operator(name, role)
    return tuple(entries.items())


def identify(header: str) -> Operator | None:
    scheme, _, token = header.partition(" ")
    if scheme != "Bearer" or not token:
        return None
    supplied = hashlib.sha256(token.encode()).hexdigest()
    entries = parse(os.getenv("OPS_OPERATORS", ""))
    # The shared token stops working as soon as anyone has their own.
    if not entries and (shared := os.getenv("OPS_TOKEN")):
        entries = ((hashlib.sha256(shared.encode()).hexdigest(), SHARED),)
    found = None
    for digest, operator in entries:
        if hmac.compare_digest(digest, supplied):
            found = operator
    return found


def main(args: list[str]) -> int:
    if len(args) != 2 or not _NAME.fullmatch(args[0]) or args[1] not in ROLES:
        print("Usage: python -m app.config.operators NAME viewer|agent|lead")
        return 2
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    print(f"Give this token to {args[0]} privately. It is not stored:\n{token}\n")
    print(f"Add this entry to OPS_OPERATORS:\n{args[0]}:{args[1]}:{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
