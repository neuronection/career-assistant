"""Read-only family user-profile envelope (schema 1) for career.

The wire contract is vendored from the family canonical
(`contracts/user-profile.schema.json`, ADR-0081 / plan 85). It uses
camelCase because the family fields are named that way; career's other
endpoints keep snake_case. This is a product-owned projection, not a
shared runtime model.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

ProfileLinkKind = Literal["linkedin", "github", "portfolio", "website", "other"]


class UserProfileLinkOut(BaseModel):
    """One ordered profile link; bounds mirror the family schema."""

    kind: ProfileLinkKind = "other"
    url: str = Field(min_length=1, max_length=500)
    label: str = Field(default="", max_length=120)


class UserProfileEnvelope(BaseModel):
    """The family user-profile envelope (`schemaVersion: 1`).

    `userId`/`email` are account identity; `fullName`/`bio`/`timezone`/
    `links` come from career's Default profile; `details` is career-owned.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    schema_version: Literal[1] = 1
    user_id: str
    display_name: str = Field(min_length=1, max_length=160)
    full_name: str = Field(default="", max_length=200)
    email: str = Field(min_length=3, max_length=320)
    avatar_url: str | None = Field(default=None, max_length=500)
    bio: str = Field(default="", max_length=2000)
    timezone: str | None = Field(default=None, max_length=64)
    links: list[UserProfileLinkOut] = Field(default_factory=list, max_length=8)
    details: dict[str, Any]
    updated_at: str
