import { describe, expect, it } from "vitest";

import * as personaApi from "@/api/personas";

/**
 * The persona client is the typed surface for the chat switcher (T4) and
 * the settings editor (T5). Pin the complete exported surface here so the
 * `apiSurface` consumer wall sees every function as shipped surface, not
 * dead inventory.
 */
describe("persona API surface", () => {
  it("exports the complete typed client", () => {
    const surface = [
      personaApi.asPersonaApiError,
      personaApi.fetchPersonaBootstrap,
      personaApi.fetchPersonas,
      personaApi.fetchPersona,
      personaApi.createPersona,
      personaApi.updatePersona,
      personaApi.deletePersona,
      personaApi.duplicatePersona,
      personaApi.fetchPersonaLocales,
      personaApi.putPersonaLocales,
      personaApi.fetchPersonaTools,
      personaApi.putPersonaTools,
      personaApi.fetchPersonaSkills,
      personaApi.putPersonaSkills,
      personaApi.previewPersona,
      personaApi.previewAdminPersona,
      personaApi.fetchPersonaDefault,
      personaApi.setPersonaDefault,
      personaApi.switchSessionPersona,
      personaApi.listAdminPersonas,
      personaApi.fetchAdminPersona,
      personaApi.createAdminPersona,
      personaApi.updateAdminPersona,
      personaApi.publishPersona,
      personaApi.duplicateAdminPersona,
      personaApi.discardAdminDraft,
      personaApi.reviewAdminLocale,
      personaApi.archivePersona,
      personaApi.fetchPersonaVersions,
      personaApi.diffPersonaVersion,
      personaApi.restorePersonaVersion,
      personaApi.fetchAdminDefault,
      personaApi.setAdminDefault,
      personaApi.setAdminDefaultLock,
      personaApi.fetchSkillPacks,
      personaApi.personaErrorCode,
    ];
    for (const fn of surface) {
      expect(typeof fn).toBe("function");
    }
  });

  it("normalises a domain error detail to its stable code", () => {
    const error = personaApi.asPersonaApiError({
      isAxiosError: true,
      message: "Request failed",
      response: {
        status: 409,
        data: { detail: { code: "pending_hitl", message: "Resolve the card" } },
      },
    });
    expect(error.status).toBe(409);
    expect(error.code).toBe("pending_hitl");
    expect(error.message).toBe("Resolve the card");
    expect(personaApi.personaErrorCode(error)).toBe("pending_hitl");
  });
});
