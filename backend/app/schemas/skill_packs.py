"""Skill-pack read schemas (plan 87a follow-up).

The persona editor pins one immutable skill-pack version, so the list surface
must expose the version UUID alongside its number and whether it is the
currently active (latest published) version for its key. ``instructions`` stays
in the payload for the existing bank-pack consumers.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel


class SkillPackOut(BaseModel):
    id: UUID
    key: str
    version: int
    title: str
    task: str
    scope: str
    status: str
    active: bool = False
    instructions: str
