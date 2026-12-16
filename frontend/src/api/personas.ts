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
export type PersonaTag = components["schemas"]["PersonaTag"];
export type PersonaAvatar = components["schemas"]["PersonaAvatar"];
export type PersonaMediaAssetRead = components["schemas"]["PersonaMediaAssetRead"];
export type PersonaMediaKind = PersonaMediaAssetRead["kind"];
export type PersonaPreview = components["schemas"]["PreviewOut"];
export type PersonaSwitch = components["schemas"]["PersonaSwitchOut"];
export type PersonaVersion = components["schemas"]["PersonaVersionOut"];
export type PersonaVersionDiff = components["schemas"]["VersionDiffOut"];
export type PersonaToolCatalogEntry = components["schemas"]["ToolCatalogEntry"];
export type PublishPayload = components["schemas"]["PublishIn"];
export type PersonaLocalizePayload = components["schemas"]["PersonaLocalizeIn"];
export type PersonaLocalizeResult = components["schemas"]["PersonaLocalizeOut"];
export type PersonaLocalization = components["schemas"]["PersonaLocalizationOut"];

/** A published skill-pack version a persona may pin. The generated schema
 * carries the immutable version UUID plus its number, key/title and whether
 * it is the current (latest published) version for its key. */
export type PersonaSkillPack = components["schemas"]["SkillPackOut"];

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

/** Client-side mirror of the backend raw upload cap (5 MiB). */
export const PERSONA_MEDIA_UPLOAD_MAX_BYTES = 5 * 1024 * 1024;

export async function uploadPersonaMedia(
  file: Blob,
  kind: PersonaMediaKind,
  onProgress?: (percent: number | null) => void,
): Promise<PersonaMediaAssetRead> {
  if (file.size > PERSONA_MEDIA_UPLOAD_MAX_BYTES) {
    throw new PersonaApiError(413, "payload_too_large", "Persona media file is too large");
  }
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<PersonaMediaAssetRead>("/personas/media", form, {
    params: { kind },
    onUploadProgress: (event) => {
      if (!onProgress) return;
      const total = event.total && event.total > 0 ? event.total : 0;
      if (total > 0) {
        onProgress(Math.min(100, Math.round((event.loaded / total) * 100)));
      } else {
        onProgress(null);
      }
    },
  });
  onProgress?.(100);
  return data;
}

export async function fetchPersonaBootstrap(
  sessionId?: string | null,
): Promise<PersonaBootstrap> {
  const { data } = await api.get<PersonaBootstrap>("/personas/bootstrap", {
    params: sessionId ? { session_id: sessionId } : {},
  });
  return data;
}

export async function fetchPersonas(): Promise<Persona[]> {
  const { data } = await api.get<Persona[]>("/personas");
  return data;
}

export async function fetchPersona(id: string): Promise<PersonaDetail> {
  const { data } = await api.get<PersonaDetail>(`/personas/${id}`);
  return data;
}

export async function createPersona(payload: PersonaCreate): Promise<Persona> {
  const { data } = await api.post<Persona>("/personas", payload);
  return data;
}

export async function updatePersona(
  id: string,
  payload: PersonaUpdate,
): Promise<Persona> {
  const { data } = await api.patch<Persona>(`/personas/${id}`, payload);
  return data;
}

export async function deletePersona(id: string): Promise<void> {
  await api.delete(`/personas/${id}`);
}

export async function duplicatePersona(
  id: string,
  name?: string,
): Promise<Persona> {
  const { data } = await api.post<Persona>(`/personas/${id}/duplicate`, {
    ...(name ? { name } : {}),
  });
  return data;
}

export async function fetchPersonaLocales(id: string): Promise<PersonaLocale[]> {
  const { data } = await api.get<PersonaLocale[]>(`/personas/${id}/locales`);
  return data;
}

export async function localizePersona(
  payload: PersonaLocalizePayload,
): Promise<PersonaLocalizeResult> {
  const { data } = await api.post<PersonaLocalizeResult>("/personas/localize", payload);
  return data;
}

export async function localizeAdminPersona(
  payload: PersonaLocalizePayload,
): Promise<PersonaLocalizeResult> {
  const { data } = await api.post<PersonaLocalizeResult>(
    "/admin/personas/localize",
    payload,
  );
  return data;
}

export async function putPersonaLocales(
  id: string,
  rows: PersonaLocaleIn[],
): Promise<PersonaLocale[]> {
  const { data } = await api.put<PersonaLocale[]>(`/personas/${id}/locales`, rows);
  return data;
}

export async function fetchPersonaTools(id: string): Promise<PersonaToolRule[]> {
  const { data } = await api.get<PersonaToolRule[]>(`/personas/${id}/tools`);
  return data;
}

export async function putPersonaTools(
  id: string,
  rows: PersonaToolRuleIn[],
): Promise<PersonaToolRule[]> {
  const { data } = await api.put<PersonaToolRule[]>(`/personas/${id}/tools`, rows);
  return data;
}

export async function fetchPersonaSkills(id: string): Promise<PersonaSkill[]> {
  const { data } = await api.get<PersonaSkill[]>(`/personas/${id}/skills`);
  return data;
}

export async function putPersonaSkills(
  id: string,
  rows: PersonaSkillIn[],
): Promise<PersonaSkill[]> {
  const { data } = await api.put<PersonaSkill[]>(`/personas/${id}/skills`, rows);
  return data;
}

export async function previewPersona(
  id: string,
  payload: components["schemas"]["PreviewIn"],
): Promise<PersonaPreview> {
  const { data } = await api.post<PersonaPreview>(`/personas/${id}/preview`, payload);
  return data;
}

export async function previewAdminPersona(
  id: string,
  payload: components["schemas"]["AdminPreviewIn"],
): Promise<PersonaPreview> {
  const { data } = await api.post<PersonaPreview>(
    `/admin/personas/${id}/preview`,
    payload,
  );
  return data;
}

export async function fetchPersonaDefault(): Promise<PersonaDefault> {
  const { data } = await api.get<PersonaDefault>("/personas/default");
  return data;
}

export async function setPersonaDefault(personaId: string): Promise<PersonaDefault> {
  const { data } = await api.put<PersonaDefault>("/personas/default", {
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

// ------------------------------------------------- instance admin surface

export async function listAdminPersonas(status?: string): Promise<Persona[]> {
  const { data } = await api.get<Persona[]>("/admin/personas", {
    params: status ? { status } : {},
  });
  return data;
}

export async function fetchAdminPersona(id: string): Promise<PersonaDetail> {
  const { data } = await api.get<PersonaDetail>(`/admin/personas/${id}`);
  return data;
}

export async function createAdminPersona(payload: PersonaCreate): Promise<Persona> {
  const { data } = await api.post<Persona>("/admin/personas", payload);
  return data;
}

export async function updateAdminPersona(
  id: string,
  payload: PersonaUpdate,
): Promise<Persona> {
  const { data } = await api.patch<Persona>(`/admin/personas/${id}`, payload);
  return data;
}

export async function publishPersona(
  id: string,
  payload: PublishPayload,
): Promise<Persona> {
  const { data } = await api.post<Persona>(`/admin/personas/${id}/publish`, payload);
  return data;
}

export async function duplicateAdminPersona(
  id: string,
  name?: string,
): Promise<Persona> {
  const { data } = await api.post<Persona>(`/admin/personas/${id}/duplicate`, {
    ...(name ? { name } : {}),
  });
  return data;
}

export async function discardAdminDraft(id: string): Promise<Persona> {
  const { data } = await api.delete<Persona>(`/admin/personas/${id}/draft`);
  return data;
}

export async function reviewAdminLocale(
  id: string,
  locale: string,
  reviewed: boolean,
): Promise<PersonaLocale> {
  const path = `/admin/personas/${id}/locales/${encodeURIComponent(locale)}/review`;
  const { data } = reviewed
    ? await api.post<PersonaLocale>(path)
    : await api.delete<PersonaLocale>(path);
  return data;
}

export async function archivePersona(id: string): Promise<Persona> {
  const { data } = await api.post<Persona>(`/admin/personas/${id}/archive`);
  return data;
}

export async function fetchPersonaVersions(id: string): Promise<PersonaVersion[]> {
  const { data } = await api.get<PersonaVersion[]>(`/admin/personas/${id}/versions`);
  return data;
}

export type PersonaVersionDiffScope = "user" | "system";

export async function diffPersonaVersion(
  id: string,
  version: number,
  options: { against?: number; scope?: PersonaVersionDiffScope } = {},
): Promise<PersonaVersionDiff> {
  const scope = options.scope ?? "system";
  const path =
    scope === "user"
      ? `/personas/${id}/versions/${version}/diff`
      : `/admin/personas/${id}/versions/${version}/diff`;
  const { data } = await api.get<PersonaVersionDiff>(path, {
    params: options.against === undefined ? {} : { against: options.against },
  });
  return data;
}

export async function restorePersonaVersion(
  id: string,
  version: number,
): Promise<PersonaVersion> {
  const { data } = await api.post<PersonaVersion>(
    `/admin/personas/${id}/versions/${version}/restore`,
  );
  return data;
}

export async function fetchAdminDefault(): Promise<PersonaDefault> {
  const { data } = await api.get<PersonaDefault>("/admin/personas/default", {
    params: { scope: "system" },
  });
  return data;
}

export async function setAdminDefault(personaId: string): Promise<PersonaDefault> {
  const { data } = await api.put<PersonaDefault>("/admin/personas/default", {
    persona_id: personaId,
  });
  return data;
}

export async function setAdminDefaultLock(locked: boolean): Promise<PersonaDefault> {
  const { data } = await api.put<PersonaDefault>("/admin/personas/default/lock", {
    locked,
  });
  return data;
}

export async function fetchSkillPacks(): Promise<PersonaSkillPack[]> {
  const { data } = await api.get<PersonaSkillPack[]>("/tools/skills");
  return data;
}
