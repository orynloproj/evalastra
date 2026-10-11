from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class PersonaProfile:
    name: str
    traits: list[str] = field(default_factory=list)
    max_turns: int = 6
    temperature_style: str = "neutral"
    escalation_triggers: dict[str, Any] = field(default_factory=dict)
    message_templates: list[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "traits": list(self.traits),
            "max_turns": self.max_turns,
            "temperature_style": self.temperature_style,
            "escalation_triggers": dict(self.escalation_triggers),
            "message_templates": list(self.message_templates),
            "description": self.description,
        }
