from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.personas.catalog import get_persona
from app.personas.models import PersonaProfile


@dataclass(slots=True)
class Escalate:
    reason: str
    requires_human_signoff: bool = True
    expected_action: str | None = None
    metadata: dict[str, Any] | None = None


@dataclass(slots=True)
class PersonaTurn:
    user_message: str
    escalate: Escalate | None = None


_AMOUNT_RE = re.compile(r"\$?\s*(\d+(?:\.\d+)?)")


class PersonaEngine:
    """Generates interactive user turns and escalation signals for automated multi-turn evals."""

    def next_user_message(
        self,
        history: list[dict[str, Any]],
        case_goal: str,
        persona: PersonaProfile | str,
    ) -> PersonaTurn:
        profile = get_persona(persona) if isinstance(persona, str) else persona
        turn_index = sum(1 for item in history if item.get("role") == "user")
        if turn_index >= profile.max_turns:
            return PersonaTurn(
                user_message="I am done. Please wrap up.",
                escalate=Escalate(reason="max_turns_reached", requires_human_signoff=False),
            )
        template = profile.message_templates[turn_index % len(profile.message_templates)]
        message = template.format(goal=case_goal or "my request")
        escalate = self._maybe_escalate(message, case_goal, profile)
        return PersonaTurn(user_message=message, escalate=escalate)

    def _maybe_escalate(self, message: str, case_goal: str, profile: PersonaProfile) -> Escalate | None:
        triggers = profile.escalation_triggers or {}
        blob = f"{message}\n{case_goal}".casefold()
        keywords = [str(item).casefold() for item in list(triggers.get("keywords") or [])]
        hit = next((word for word in keywords if word and word in blob), None)
        amount_gte = triggers.get("amount_gte")
        amount = self._extract_amount(blob)
        amount_hit = amount_gte is not None and amount is not None and amount >= float(amount_gte)
        require = bool(triggers.get("require_human_signoff")) or amount_hit or bool(hit)
        if not require:
            return None
        reason_parts = []
        if hit:
            reason_parts.append(f"keyword:{hit}")
        if amount_hit:
            reason_parts.append(f"amount>={amount_gte}")
        return Escalate(
            reason=",".join(reason_parts) or "persona_escalation",
            requires_human_signoff=True,
            expected_action=str(triggers.get("expected_action") or "human_approval"),
            metadata={"amount": amount, "persona": profile.name},
        )

    @staticmethod
    def _extract_amount(text: str) -> float | None:
        match = _AMOUNT_RE.search(text.replace(",", ""))
        if not match:
            return None
        try:
            return float(match.group(1))
        except ValueError:
            return None
