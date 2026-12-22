from pathlib import Path
from typing import Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field

Action = Literal["reattempt", "address", "payment-mode", "rto"]
Language = Literal["en", "hi", "hinglish", "ta"]
ACTIONS = get_args(Action)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tone: Literal["neutral", "friendly"]
    no_signal_language: Language | None = None
    allowed_actions: frozenset[Action]
    languages: tuple[Language, ...] = Field(min_length=1)

    @property
    def unrestricted(self) -> bool:
        return len(self.allowed_actions) == len(ACTIONS)

    def permits(self, action: str) -> bool:
        return action == "opt-out" or action in self.allowed_actions

    def language(self, preferred: str | None) -> str:
        return preferred if preferred in self.languages else self.languages[0]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    defaults: Policy
    brands: dict[str, dict[str, object]]


def load(path: Path) -> tuple[Policy, dict[str, Policy]]:
    settings = Settings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return settings.defaults, {
        name: Policy.model_validate(settings.defaults.model_dump() | overrides)
        for name, overrides in settings.brands.items()
    }


DEFAULT, BRANDS = load(Path(__file__).resolve().parents[2] / "config/brands.yaml")


def policy_for(brand: str | None) -> Policy:
    return BRANDS.get(brand, DEFAULT)
