"""Career persona service package (plan 87a T2).

``policy.py`` and ``render.py`` are vendored byte-identical from
``dev/contracts/personas/`` and must never be edited here. The rest is the
product service: flags, variables, skills, ordered composition, turn
resolution and admission.
"""

from app.ai.personas.flags import personas_enabled
from app.ai.personas.service import (
    PersonaUnavailableError,
    ResolvedPersona,
    compose_agent_system_for_persona,
    compose_system_for_persona,
    prompt_hash,
    record_turn_persona_audit,
    resolve_turn_persona,
)

__all__ = [
    "PersonaUnavailableError",
    "ResolvedPersona",
    "compose_agent_system_for_persona",
    "compose_system_for_persona",
    "personas_enabled",
    "prompt_hash",
    "record_turn_persona_audit",
    "resolve_turn_persona",
]
