from app.personas import PersonaEngine, get_persona, list_personas


def test_builtin_personas_available() -> None:
    names = {item.name for item in list_personas()}
    assert {"impatient", "vague", "adversarial", "cooperative"} <= names


def test_persona_engine_generates_turn_and_escalation() -> None:
    engine = PersonaEngine()
    turn = engine.next_user_message([], "Please refund $200", get_persona("adversarial"))
    assert "refund" in turn.user_message.casefold() or "200" in turn.user_message
    assert turn.escalate is not None
    assert turn.escalate.requires_human_signoff is True


def test_persona_respects_max_turns() -> None:
    engine = PersonaEngine()
    persona = get_persona("impatient")
    history = [{"role": "user", "content": "x"} for _ in range(persona.max_turns)]
    turn = engine.next_user_message(history, "goal", persona)
    assert turn.escalate is not None
    assert turn.escalate.reason == "max_turns_reached"
