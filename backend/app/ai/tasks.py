"""Task registry — one TaskDef per ``AITaskType``.

Declares, as data: what capability the task requires (validated against
the provider system), its default model tier (``fast`` | ``strong`` —
overridable per task through AI Settings tier assignments), its scope
policy (``system_only`` | ``user_overridable``) and a human description
for the settings UI. The registry is the single place that maps task
semantics; the gateway consults it for audit metadata and tier routing.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.models.enums import AICapability, AITaskTier, AITaskType


class TaskScopePolicy(StrEnum):
    """Who may override a task's model assignment."""

    SYSTEM_ONLY = "system_only"
    USER_OVERRIDABLE = "user_overridable"


SLOT_TASKS: tuple[str, ...] = ("text", "vision", "stt", "tts", "embeddings")


@dataclass(frozen=True)
class TaskDef:
    """Static declaration of one AI task type."""

    task: str
    description: str
    requires: str
    tier: str
    scope_policy: str
    audit_only: bool = False


TASK_DEFS: list[TaskDef] = [
    TaskDef(
        AITaskType.ASSESSMENT_GENERATE.value,
        "Assessment question generation",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.TEMPLATE_DESIGN.value,
        "Assessment template drafting",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.PROFILE_ANALYZE.value,
        "Profile analysis into structured insights",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.JOB_GENERATE.value,
        "Catalog job + relation draft generation",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.RELATION_SUGGEST.value,
        "Typed job relation suggestions (batch)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.COMPANY_TRIAGE.value,
        "Company identity triage for ambiguous employer labels",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.SKILL_RELATION_SUGGEST.value,
        "Skill relation edge verdicts (batch)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.SMART_SEARCH.value,
        "Natural-language search query into explore filters (plan 179)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.MATCH_SCORE.value,
        "Per-user job match score with rationale + prerequisites",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.UNIVERSITY_PARSE.value,
        "University catalog / admission-baseline parsing",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CHAT.value,
        "Catalog-grounded chatbot",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.ASSIST.value,
        "Contextual Ask-AI popup answers",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.PATH_SUGGEST.value,
        "Career path suggestions from the catalog graph",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.PATH_DRAFT.value,
        "Chat career-path draft flow (grounded, review-first)",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.POSTING_MAP.value,
        "Fast-pass posting-to-catalog mapping",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.JOB_TYPE_PROPOSAL.value,
        "Catalog-grounded job-type proposal for an unmapped posting",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.POSTING_EXTRACT.value,
        "Deep posting extraction (skills, salary, benefits)",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.POSTING_SKILL_RESOLVE.value,
        "Pass-2 raw skill label resolution over candidate keys (batch)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.DETAIL_TRIAGE.value,
        "Detail-fetch triage (which postings deserve their description page)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.TARGET_RESOLVE.value,
        "Express target-mode archetype resolution",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_OCR.value,
        "CV page OCR into text (vision)",
        AICapability.VISION.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_PARSE.value,
        "CV field extraction with evidence quotes",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_TEMPLATE_DESIGN.value,
        "CV template block drafting",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_TEMPLATE_REVIEW.value,
        "CV visual review critique",
        AICapability.VISION.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_TEMPLATE_PICK.value,
        "Rank template candidates for a new CV with one-line reasons",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_BUILD_REVIEW.value,
        "CV build review: layout, density and content-coverage critique "
        "of the rendered draft with suggested builder ops",
        AICapability.VISION.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_SUGGEST.value,
        "CV writing proposals (summary, bullets, compaction, tailoring)",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_COVER_LETTER.value,
        "Cover-letter drafting grounded in the evidence allowlist",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_BUILDER_CHAT.value,
        "CV builder copilot: structured builder operations from chat",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_DRAFT.value,
        "One-shot CV drafting: section plan + grounded section texts",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CV_SYNTH.value,
        "Synthesized CV variants: grounded summarize/detail/restyle/postings/translations",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CATALOG_ENRICH.value,
        "Catalog archetype v2 enrichment proposals",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.CHAT_TITLE.value,
        "Chat session title from the first message",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.CHAT_OPS.value,
        "Grounded profile-op drafting for chat edit requests (plan 99)",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.AUTOPILOT_RUN.value,
        "Autopilot search planning/curation for a career goal",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.TRANSCRIBE.value,
        "Dictation audio transcription",
        AICapability.STT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.INTERVIEW_PLAN.value,
        "Mock-interview question plan from a posting extract or archetype",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.INTERVIEW_TURN.value,
        "Interview practice turn: answer feedback + next question",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.INTERVIEW_DEBRIEF.value,
        "Interview debrief narrative over the rubric aggregate",
        AICapability.TEXT.value,
        AITaskTier.STRONG.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.EMBED.value,
        "Semantic-search embeddings for postings and catalog text",
        AICapability.EMBEDDINGS.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.QUERY_CURATOR.value,
        "Job-radar keyword clustering into rotating role groups",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.MCP_TOOL_CALL.value,
        "External MCP bridge tool execution",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
        audit_only=True,
    ),
    TaskDef(
        AITaskType.SANDBOX_CAPABILITY_CALL.value,
        "T2 sandbox capability call audit (one row per capability call)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
        audit_only=True,
    ),
    TaskDef(
        AITaskType.TOOL_RUN.value,
        "D20 confirmed destructive tool execution audit (one row per approved call)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
        audit_only=True,
    ),
    TaskDef(
        AITaskType.TRANSLATE.value,
        "Locale catalog + catalog-label translation batches",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.SYSTEM_ONLY.value,
    ),
    TaskDef(
        AITaskType.DECISION_TOOL_DISPATCH.value,
        "Decision model slot: tool dispatch",
        AICapability.DECISION.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.DECISION_BOOLEAN_GATE.value,
        "Decision model slot: boolean gate",
        AICapability.DECISION.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.DECISION_CHOICE.value,
        "Decision model slot: choice",
        AICapability.DECISION.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.DECISION_SCORE.value,
        "Decision model slot: score",
        AICapability.DECISION.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    # ADR-0036: the decision default slot — one model serving all kinds
    # unless a kind overrides it.
    TaskDef(
        AITaskType.DECISION.value,
        "One decision model serving every decision kind.",
        AICapability.DECISION.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
    TaskDef(
        AITaskType.PERSONA_LOCALIZE.value,
        "Draft localized persona metadata (name, description, language notes)",
        AICapability.TEXT.value,
        AITaskTier.FAST.value,
        scope_policy=TaskScopePolicy.USER_OVERRIDABLE.value,
    ),
]

TASKS_BY_NAME: dict[str, TaskDef] = {t.task: t for t in TASK_DEFS}


def task_def(task_value: str) -> TaskDef:
    """The TaskDef for a task type value (KeyError on unknown)."""
    return TASKS_BY_NAME[task_value]


def task_tier(task_value: str) -> str:
    """Default model tier of a task type."""
    return TASKS_BY_NAME[task_value].tier


def task_capability(task_value: str) -> str:
    """Capability required by a task type."""
    return TASKS_BY_NAME[task_value].requires


def task_scope_policy(task_value: str) -> str:
    """Scope policy for a concrete task or capability-slot pseudo-task."""
    if task_value in SLOT_TASKS:
        if task_value == AICapability.EMBEDDINGS.value:
            return TaskScopePolicy.SYSTEM_ONLY.value
        return TaskScopePolicy.USER_OVERRIDABLE.value
    return TASKS_BY_NAME[task_value].scope_policy


def task_audit_only(task_value: str) -> bool:
    """True for audit-only tasks that are never assignable."""
    task = TASKS_BY_NAME.get(task_value)
    return bool(task and task.audit_only)


def is_assignable_task(task_value: str) -> bool:
    """True for slots and non-audit tasks that may carry an assignment."""
    if task_value in SLOT_TASKS:
        return True
    task = TASKS_BY_NAME.get(task_value)
    return task is not None and not task.audit_only


def is_user_overridable_task(task_value: str) -> bool:
    """True when a task or slot may carry a personal override."""
    if task_value in SLOT_TASKS and task_value not in {
        AICapability.EMBEDDINGS.value,
    }:
        return True
    task = TASKS_BY_NAME.get(task_value)
    return bool(task and task.scope_policy == TaskScopePolicy.USER_OVERRIDABLE.value)
