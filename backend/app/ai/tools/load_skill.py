"""``load_skill`` — read a published chat skill's frozen instructions.

Career has no ``ask_user``/``tool_search`` in the chat registry (plan 87a
§7.3). ``load_skill`` is the only internal tool personas add: it lets an
``available`` chat skill become usable without widening the model's tool
surface. The handler reads the turn's frozen ``ToolContext.skill_keys`` /
``skill_instructions``; it cannot bind a tool, cannot read an unpublished
skill, and a key outside the frozen set is a typed denial.
"""

from pydantic import BaseModel, Field

from app.ai.tools.base import AITool, ToolContext, ToolRiskClass, ToolScope
from app.core.errors import PermissionDeniedError


class LoadSkillInput(BaseModel):
    """One advertised chat-skill key from the persona's catalog."""

    skill_key: str = Field(min_length=1, max_length=80)


async def _load_skill(db, ctx: ToolContext, args: LoadSkillInput) -> dict:
    """Return the frozen instructions for an advertised skill key."""
    if args.skill_key not in ctx.skill_keys:
        # Never echo the key list: the denial names only the requested key.
        raise PermissionDeniedError(
            f"skill {args.skill_key!r} is not available in this persona/turn"
        )
    return {
        "skill_key": args.skill_key,
        "instructions": ctx.skill_instructions.get(args.skill_key, ""),
    }


LOAD_SKILL_TOOL = AITool(
    key="load_skill",
    title="Load skill instructions",
    description=(
        "Load the full instructions of one advertised chat skill. Use a "
        "skill_key from the AVAILABLE SKILLS catalog. Instructions only — "
        "this cannot enable a tool."
    ),
    input_model=LoadSkillInput,
    handler=_load_skill,
    scope=ToolScope.READ,
    risk_class=ToolRiskClass.READ_ONLY,
    cost_hint="cheap",
    requires_user=True,
    category="system",
    internal=True,
    persona_selectable=False,
    always_on=True,
    default_enabled=True,
)
