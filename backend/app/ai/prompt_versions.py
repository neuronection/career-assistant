"""Prompt versions — a prompt change is a visible, revertable event.

Every audit row in ``ai_generations`` records the version of the system
prompt in effect, so a prompt edit is traceable per generation. Discipline:
bump a task's version in the SAME commit that changes its prompt text, and
re-bless the golden eval fixtures (``app/ai/evals``) — the eval suite fails
on a version bump it hasn't been re-blessed for, the same way ruff/pytest
block commits.

Persona exception (plan 87 §4.2 rule 2 / §4.13): the default and full-set
chat composition are byte-identical to the pre-persona prompt, so
``PROMPT_VERSIONS[CHAT]`` stays put. Only the proper-subset capability
generator is a prompt-composition change; it records its own version through
:func:`persona_prompt_version` so a subset turn is attributable without
signalling a base-prompt change on every other turn.
"""

from app.models.enums import AITaskType

PROMPT_VERSIONS: dict[str, int] = {
    AITaskType.ASSESSMENT_GENERATE.value: 1,
    AITaskType.TEMPLATE_DESIGN.value: 1,
    AITaskType.PROFILE_ANALYZE.value: 1,
    AITaskType.JOB_GENERATE.value: 2,
    AITaskType.PATH_DRAFT.value: 1,
    AITaskType.RELATION_SUGGEST.value: 1,
    AITaskType.SKILL_RELATION_SUGGEST.value: 2,
    AITaskType.SMART_SEARCH.value: 1,
    AITaskType.MATCH_SCORE.value: 1,
    AITaskType.UNIVERSITY_PARSE.value: 1,
    AITaskType.CHAT.value: 14,
    AITaskType.CHAT_OPS.value: 2,
    AITaskType.ASSIST.value: 2,
    AITaskType.PATH_SUGGEST.value: 1,
    AITaskType.POSTING_MAP.value: 1,
    AITaskType.JOB_TYPE_PROPOSAL.value: 1,
    AITaskType.POSTING_EXTRACT.value: 4,
    AITaskType.POSTING_SKILL_RESOLVE.value: 1,
    AITaskType.DETAIL_TRIAGE.value: 1,
    AITaskType.COMPANY_TRIAGE.value: 1,
    AITaskType.TARGET_RESOLVE.value: 1,
    AITaskType.CV_OCR.value: 1,
    AITaskType.CV_PARSE.value: 1,
    AITaskType.CV_TEMPLATE_DESIGN.value: 1,
    AITaskType.CV_TEMPLATE_REVIEW.value: 1,
    AITaskType.CV_TEMPLATE_PICK.value: 1,
    AITaskType.CV_BUILD_REVIEW.value: 1,
    AITaskType.CV_SUGGEST.value: 1,
    AITaskType.CV_COVER_LETTER.value: 1,
    AITaskType.CV_BUILDER_CHAT.value: 4,
    AITaskType.CV_DRAFT.value: 1,
    AITaskType.CV_SYNTH.value: 1,
    AITaskType.CATALOG_ENRICH.value: 1,
    AITaskType.AUTOPILOT_RUN.value: 7,
    AITaskType.INTERVIEW_PLAN.value: 1,
    AITaskType.INTERVIEW_TURN.value: 1,
    AITaskType.INTERVIEW_DEBRIEF.value: 1,
    AITaskType.EMBED.value: 1,
    AITaskType.QUERY_CURATOR.value: 1,
    AITaskType.MCP_TOOL_CALL.value: 1,
    AITaskType.SANDBOX_CAPABILITY_CALL.value: 1,
    AITaskType.TOOL_RUN.value: 1,
    AITaskType.TRANSLATE.value: 1,
    AITaskType.TRANSCRIBE.value: 1,
    AITaskType.CHAT_TITLE.value: 1,
    # Decision slots resolve through the decision funnel, never the
    # gateway's prompt path — pinned at 1 to keep the every-task
    # coverage invariant intact.
    AITaskType.DECISION.value: 1,
    AITaskType.DECISION_TOOL_DISPATCH.value: 1,
    AITaskType.DECISION_BOOLEAN_GATE.value: 1,
    AITaskType.DECISION_CHOICE.value: 1,
    AITaskType.DECISION_SCORE.value: 1,
    AITaskType.PERSONA_LOCALIZE.value: 1,
}

#: The only persona path that re-blesses a task prompt: a proper subset
#: capability section is generated instead of the hand-written full-set
#: prose. Everything else (flag off, no persona, full bound) keeps
#: ``PROMPT_VERSIONS`` exactly as it was.
PERSONA_SUBSET_PROMPT_VERSIONS: dict[str, int] = {
    AITaskType.CHAT.value: 15,
}


def prompt_version(task_value: str) -> str:
    """Version label (``v1``, ``v2``…) of the prompt in effect for a task."""
    return f"v{PROMPT_VERSIONS[task_value]}"


def persona_prompt_version(task_value: str, *, subset: bool) -> str:
    """The version a persona turn records.

    ``subset=False`` is the default/full-set path and returns the unchanged
    task version. ``subset=True`` returns the subset re-bless version, so a
    subset turn is attributable while the base prompt version stays stable.
    """
    version = PERSONA_SUBSET_PROMPT_VERSIONS.get(task_value) if subset else None
    if version is None:
        return prompt_version(task_value)
    return f"v{version}"
