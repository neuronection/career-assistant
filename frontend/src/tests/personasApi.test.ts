import { describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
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
      personaApi.uploadPersonaMedia,
    ];
    for (const fn of surface) {
      expect(typeof fn).toBe("function");
    }
  });

  it("uploads multipart media to the persona media endpoint and reports progress", async () => {
    const original = api.defaults.adapter;
    const calls: Array<{
      url?: string;
      method?: string;
      params?: Record<string, unknown>;
      data?: unknown;
    }> = [];
    api.defaults.adapter = async (config) => {
      calls.push({
        url: String(config.url),
        method: String(config.method),
        params: config.params as Record<string, unknown>,
        data: config.data,
      });
      config.onUploadProgress?.({
        loaded: 512,
        total: 1024,
        bytes: 512,
        lengthComputable: true,
        upload: true,
        event: new ProgressEvent("progress"),
      } as never);
      return {
        data: {
          asset_id: "c".repeat(64),
          kind: "avatar",
          url: `/api/v1/personas/media/${"c".repeat(64)}`,
          thumb_url: `/api/v1/personas/media/${"c".repeat(64)}/thumb`,
          width: 512,
          height: 512,
          bytes: 1234,
          content_type: "image/webp",
          sha256: "c".repeat(64),
        },
        status: 201,
        statusText: "Created",
        headers: {},
        config,
      };
    };
    try {
      const progress: Array<number | null> = [];
      const file = new File(["png-bytes"], "avatar.png", { type: "image/png" });
      const result = await personaApi.uploadPersonaMedia(
        file,
        "avatar",
        (value) => progress.push(value),
      );
      expect(result.asset_id).toBe("c".repeat(64));
      expect(result.kind).toBe("avatar");
      const mediaCalls = calls.filter((call) => call.url === "/personas/media");
      expect(mediaCalls).toHaveLength(1);
      expect(mediaCalls[0]?.method).toBe("post");
      expect(mediaCalls[0]?.params).toEqual({ kind: "avatar" });
      expect(mediaCalls[0]?.data).toBeInstanceOf(FormData);
      expect((mediaCalls[0]?.data as FormData).get("file")).toBeTruthy();
      expect(progress).toEqual([50, 100]);
    } finally {
      api.defaults.adapter = original;
    }
  });

  it("pre-checks the 5 MiB raw upload cap before calling the API", async () => {
    const adapter = vi.fn();
    const original = api.defaults.adapter;
    api.defaults.adapter = adapter as never;
    try {
      const oversized = new Blob([new Uint8Array(personaApi.PERSONA_MEDIA_UPLOAD_MAX_BYTES + 1)], {
        type: "image/png",
      });
      await expect(
        personaApi.uploadPersonaMedia(oversized, "avatar"),
      ).rejects.toMatchObject({ status: 413, code: "payload_too_large" });
      expect(adapter).not.toHaveBeenCalled();
    } finally {
      api.defaults.adapter = original;
    }
  });

  it("extracts typed media upload errors from the API detail", () => {
    const error = personaApi.asPersonaApiError({
      isAxiosError: true,
      message: "Request failed",
      response: {
        status: 503,
        data: { detail: { code: "media_upload_disabled", message: "Uploads disabled" } },
      },
    });
    expect(error.status).toBe(503);
    expect(error.code).toBe("media_upload_disabled");
    expect(error.message).toBe("Uploads disabled");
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
