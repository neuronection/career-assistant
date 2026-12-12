import axios from "axios";

import { api } from "@/api/client";
import type { components } from "@/types/api.gen";

/**
 * Persona API client (plan 87a §9).
 *
 * The generated OpenAPI types stay the source of truth; this module only
 * adds the thin call surface the chat header and the settings pages share.
 */
export type Persona = components["schemas"]["PersonaOut"];
export type PersonaDetail = components["schemas"]["PersonaDetailOut"];
export type PersonaBootstrap = components["schemas"]["PersonaBootstrapOut"];
export type PersonaDefault = components["schemas"]["DefaultPersonaOut"];
export type PersonaCreate = components["schemas"]["PersonaCreate"];
export type PersonaUpdate = components["schemas"]["PersonaUpdate"];
export type PersonaLocale = components["schemas"]["LocaleVariantOut"];
export type PersonaLocaleIn = components["schemas"]["LocaleVariantIn"];
export type PersonaToolRule = components["schemas"]["ToolRuleOut"];
export type PersonaToolRuleIn = components["schemas"]["ToolRuleIn"];
export type PersonaSkill = components["schemas"]["SkillDefaultOut"];
export type PersonaSkillIn = components["schemas"]["SkillDefaultIn"];
export type PersonaPreview = components["schemas"]["PreviewOut"];
export type PersonaSwitch = components["schemas"]["PersonaSwitchOut"];

/** A domain error whose `detail` carries the server's stable code. */
export class PersonaApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, code: string | null, message: string) {
    super(message);
    this.name = "PersonaApiError";
    this.status = status;
    this.code = code;
  }
}

interface PersonaErrorDetail {
  code?: unknown;
  message?: unknown;
}

/** Normalise the API's `{code, message}` detail (or a plain string). */
export function asPersonaApiError(error: unknown): PersonaApiError {
  if (error instanceof PersonaApiError) return error;
  if (!axios.isAxiosError(error)) {
    return new PersonaApiError(0, null, error instanceof Error ? error.message : "");
  }
  const status = error.response?.status ?? 0;
  const detail: unknown = error.response?.data?.detail;
  if (detail !== null && typeof detail === "object") {
    const record = detail as PersonaErrorDetail;
    const code = typeof record.code === "string" ? record.code : null;
    const message =
      typeof record.message === "string"
        ? record.message
        : typeof detail === "string"
          ? detail
          : error.message;
    return new PersonaApiError(status, code, message);
  }
  return new PersonaApiError(
    status,
    null,
    typeof detail === "string" ? detail : error.message,
  );
}

export function personaErrorCode(error: unknown): string | null {
  return asPersonaApiError(error).code;
}

export async function fetchPersonaBootstrap(
  sessionId?: string | null,
): Promise<PersonaBootstrap> {
  const { data } = await api.get<PersonaBootstrap>("/ai/personas/bootstrap", {
    params: sessionId ? { session_id: sessionId } : {},
  });
  return data;
}

export async function fetchPersonas(): Promise<Persona[]> {
  const { data } = await api.get<Persona[]>("/ai/personas");
  return data;
}

export async function fetchPersona(id: string): Promise<PersonaDetail> {
  const { data } = await api.get<PersonaDetail>(`/ai/personas/${id}`);
  return data;
}

export async function createPersona(payload: PersonaCreate): Promise<Persona> {
  const { data } = await api.post<Persona>("/ai/personas", payload);
  return data;
}

export async function updatePersona(
  id: string,
  payload: PersonaUpdate,
): Promise<Persona> {
  const { data } = await api.patch<Persona>(`/ai/personas/${id}`, payload);
  return data;
}

export async function deletePersona(id: string): Promise<void> {
  await api.delete(`/ai/personas/${id}`);
}

export async function duplicatePersona(
  id: string,
  name?: string,
): Promise<Persona> {
  const { data } = await api.post<Persona>(`/ai/personas/${id}/duplicate`, {
    ...(name ? { name } : {}),
  });
  return data;
}

export async function fetchPersonaLocales(id: string): Promise<PersonaLocale[]> {
  const { data } = await api.get<PersonaLocale[]>(`/ai/personas/${id}/locales`);
  return data;
}

export async function putPersonaLocales(
  id: string,
  rows: PersonaLocaleIn[],
): Promise<PersonaLocale[]> {
  const { data } = await api.put<PersonaLocale[]>(`/ai/personas/${id}/locales`, rows);
  return data;
}

export async function fetchPersonaTools(id: string): Promise<PersonaToolRule[]> {
  const { data } = await api.get<PersonaToolRule[]>(`/ai/personas/${id}/tools`);
  return data;
}

export async function putPersonaTools(
  id: string,
  rows: PersonaToolRuleIn[],
): Promise<PersonaToolRule[]> {
  const { data } = await api.put<PersonaToolRule[]>(`/ai/personas/${id}/tools`, rows);
  return data;
}

export async function fetchPersonaSkills(id: string): Promise<PersonaSkill[]> {
  const { data } = await api.get<PersonaSkill[]>(`/ai/personas/${id}/skills`);
  return data;
}

export async function putPersonaSkills(
  id: string,
  rows: PersonaSkillIn[],
): Promise<PersonaSkill[]> {
  const { data } = await api.put<PersonaSkill[]>(`/ai/personas/${id}/skills`, rows);
  return data;
}

export async function previewPersona(
  id: string,
  payload: components["schemas"]["PreviewIn"],
): Promise<PersonaPreview> {
  const { data } = await api.post<PersonaPreview>(`/ai/personas/${id}/preview`, payload);
  return data;
}

export async function fetchPersonaDefault(): Promise<PersonaDefault> {
  const { data } = await api.get<PersonaDefault>("/ai/persona-defaults");
  return data;
}

export async function setPersonaDefault(personaId: string): Promise<PersonaDefault> {
  const { data } = await api.put<PersonaDefault>("/ai/persona-defaults", {
    persona_id: personaId,
  });
  return data;
}

export async function switchSessionPersona(
  sessionId: string,
  personaId: string,
  locale?: string | null,
): Promise<PersonaSwitch> {
  const { data } = await api.post<PersonaSwitch>(
    `/chat/sessions/${sessionId}/persona`,
    locale ? { persona_id: personaId, locale } : { persona_id: personaId },
  );
  return data;
}
