import { beforeEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { TooltipProvider } from "@neuronection/assistant-ui";

import {
  cv,
  detachSynthPin,
  fetchCv,
  openInspectorTab,
  patchCv,
  preview,
  previewCv,
  resetCvStudioMocks,
  setContext,
  setContextItem,
} from "@/tests/cvStudioHarness";
import { CvBuilder } from "@/features/cv/pages/CvBuilder";
import { CvStudio } from "@/features/cv/pages/CvStudio";
import { CvTemplateEditor } from "@/features/cv/pages/CvTemplateEditor";

function renderBuilder() {
  return render(
    <TooltipProvider>
      <MemoryRouter initialEntries={["/cv/cv-1"]}>
        <Routes>
          <Route path="/cv" element={<CvStudio />} />
          <Route path="/cv/:id" element={<CvBuilder />} />
          <Route path="/cv/templates/:id" element={<CvTemplateEditor />} />
        </Routes>
      </MemoryRouter>
    </TooltipProvider>
  );
}

function previewWithExperience() {
  return {
    ...preview,
    resolution: {
      ...preview.resolution,
      snapshot: {
        experience: [
          {
            id: "exp-1",
            title: "DevOps intern",
            org: "Acme",
            start: "2025-01",
            end: "2025-12",
            description: "Built QA tooling.",
            achievements: [{ text: "Shipped the QA harness" }],
          },
        ],
      },
      snapshot_index: { experience: ["exp-1"], skills: ["sk-1"] },
    },
  };
}

function mockPreviewWithExperience() {
  const base = previewWithExperience();
  previewCv.mockImplementation(async () => {
    const last = patchCv.mock.calls[patchCv.mock.calls.length - 1]?.[1] as
      | { working_content?: { blocks?: typeof preview.blocks } }
      | undefined;
    return {
      ...base,
      blocks: last?.working_content?.blocks ?? base.blocks,
    };
  });
}

async function addItemsSection() {
  await screen.findByTestId("preview-frame");
  await openInspectorTab("sections");
  fireEvent.click(screen.getByTestId("add-section-button"));
  fireEvent.click(await screen.findByTestId("add-block-items"));
  await waitFor(() => expect(patchCv).toHaveBeenCalled());
}

beforeEach(resetCvStudioMocks);

describe("CvBuilder — plan 230 U1 section rows + drawer", () => {
  it("renders included items as rows and removes through context exclude", async () => {
    mockPreviewWithExperience();
    renderBuilder();
    await addItemsSection();
    const row = await screen.findByTestId("section-item-2-row-exp-1");
    expect(row).toHaveTextContent("DevOps intern");
    expect(row).toHaveTextContent("Acme");
    fireEvent.click(screen.getByTestId("section-item-2-remove-exp-1"));
    await waitFor(() =>
      expect(setContextItem).toHaveBeenCalledWith(
        "cv-1",
        "experience",
        "exp-1",
        false
      )
    );
    expect(await screen.findByTestId("undo-notice-host")).toHaveTextContent(
      "Removed DevOps intern from this CV"
    );
  });

  it("opens the item drawer from the section row and saves CV-locally with the raw CAS token", async () => {
    const user = userEvent.setup();
    mockPreviewWithExperience();
    renderBuilder();
    await addItemsSection();
    fireEvent.click(await screen.findByTestId("section-item-2-edit-exp-1"));
    const drawer = await screen.findByTestId("item-drawer");
    expect(drawer).toBeInTheDocument();
    const title = await screen.findByTestId("item-drawer-input-title");
    await user.clear(title);
    await user.type(title, "Senior DevOps intern");
    await user.click(screen.getByTestId("item-drawer-save"));
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    const body = patchCv.mock.calls[patchCv.mock.calls.length - 1][1] as {
      expected_updated_at?: string;
      working_content: { overrides: Record<string, { title?: string }> };
    };
    expect(body.expected_updated_at).toBe(cv.updated_at);
    expect(body.working_content.overrides["experience:exp-1"].title).toBe(
      "Senior DevOps intern"
    );
  });

  it("preserves local edits on a CAS conflict and reloads deliberately", async () => {
    const user = userEvent.setup();
    mockPreviewWithExperience();
    renderBuilder();
    await addItemsSection();
    patchCv.mockRejectedValueOnce({
      response: {
        status: 409,
        data: {
          detail: {
            message: "stale",
            current: { ...cv, title: "Server title" },
          },
        },
      },
    });
    fireEvent.click(await screen.findByTestId("section-item-2-edit-exp-1"));
    const title = await screen.findByTestId("item-drawer-input-title");
    await user.clear(title);
    await user.type(title, "Local edit");
    await user.click(screen.getByTestId("item-drawer-save"));
    expect(await screen.findByTestId("cv-conflict-banner")).toHaveTextContent(
      "This CV changed in another tab"
    );
    expect(screen.getByTestId("item-drawer-conflict")).toBeInTheDocument();
    expect(await screen.findByTestId("item-drawer-input-title")).toHaveValue(
      "Local edit"
    );
    const fetchCalls = fetchCv.mock.calls.length;
    fireEvent.click(screen.getByTestId("item-drawer-reload"));
    await waitFor(() =>
      expect(fetchCv.mock.calls.length).toBeGreaterThan(fetchCalls)
    );
  });

  it("keeps local edits on Keep editing and saves with the server CAS token", async () => {
    const user = userEvent.setup();
    mockPreviewWithExperience();
    renderBuilder();
    await addItemsSection();
    patchCv.mockRejectedValueOnce({
      response: {
        status: 409,
        data: {
          detail: {
            message: "stale",
            current: {
              ...cv,
              title: "Server title",
              updated_at: "2026-09-04T11:00:00Z",
            },
          },
        },
      },
    });
    fireEvent.click(await screen.findByTestId("section-item-2-edit-exp-1"));
    const title = await screen.findByTestId("item-drawer-input-title");
    await user.clear(title);
    await user.type(title, "Kept edit");
    await user.click(screen.getByTestId("item-drawer-save"));
    const alert = await screen.findByTestId("item-drawer-conflict");
    expect(alert).toHaveTextContent("Server title");
    fireEvent.click(screen.getByTestId("item-drawer-keep"));
    expect(screen.queryByTestId("item-drawer-conflict")).toBeNull();

    const before = patchCv.mock.calls.length;
    await user.click(screen.getByTestId("item-drawer-save"));
    await waitFor(() => expect(patchCv.mock.calls.length).toBeGreaterThan(before));
    const body = patchCv.mock.calls[patchCv.mock.calls.length - 1][1] as {
      expected_updated_at?: string;
      working_content: { overrides: Record<string, { title?: string }> };
    };
    expect(body.expected_updated_at).toBe("2026-09-04T11:00:00Z");
    expect(body.working_content.overrides["experience:exp-1"].title).toBe(
      "Kept edit"
    );
  });

  it("retries the recomputed patch from the drawer after Keep editing", async () => {
    const user = userEvent.setup();
    mockPreviewWithExperience();
    renderBuilder();
    await addItemsSection();
    patchCv.mockRejectedValueOnce({
      response: {
        status: 409,
        data: {
          detail: {
            message: "stale",
            current: {
              ...cv,
              title: "Server title",
              updated_at: "2026-09-04T12:00:00Z",
            },
          },
        },
      },
    });
    fireEvent.click(await screen.findByTestId("section-item-2-edit-exp-1"));
    const title = await screen.findByTestId("item-drawer-input-title");
    await user.clear(title);
    await user.type(title, "First local edit");
    await user.click(screen.getByTestId("item-drawer-save"));
    await screen.findByTestId("item-drawer-conflict");
    fireEvent.click(screen.getByTestId("item-drawer-keep"));
    await user.clear(title);
    await user.type(title, "Second local edit");
    const before = patchCv.mock.calls.length;
    fireEvent.click(screen.getByTestId("item-drawer-retry"));
    await waitFor(() => expect(patchCv.mock.calls.length).toBeGreaterThan(before));
    const body = patchCv.mock.calls[patchCv.mock.calls.length - 1][1] as {
      expected_updated_at?: string;
      working_content: { overrides: Record<string, { title?: string }> };
    };
    expect(body.expected_updated_at).toBe("2026-09-04T12:00:00Z");
    expect(body.working_content.overrides["experience:exp-1"].title).toBe(
      "Second local edit"
    );
  });

  it("shows Not saved — Retry for a non-conflict autosave failure", async () => {
    mockPreviewWithExperience();
    patchCv.mockRejectedValueOnce(new Error("network down"));
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("configure-section-1"));
    const editor = await screen.findByTestId("summary-text-1");
    fireEvent.change(editor, { target: { value: "A different summary." } });
    expect(await screen.findByTestId("autosave-error")).toHaveTextContent(
      "Not saved — Retry"
    );
    const failedCalls = patchCv.mock.calls.length;
    fireEvent.click(screen.getByTestId("autosave-retry"));
    await waitFor(() =>
      expect(patchCv.mock.calls.length).toBeGreaterThan(failedCalls)
    );
  });

  it("keeps the Skills manager as the single include/order surface with undo", async () => {
    mockPreviewWithExperience();
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("add-section-button"));
    fireEvent.click(await screen.findByTestId("add-block-skills"));
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    const checkbox = await screen.findByTestId("skills-check-sk-1");
    fireEvent.click(checkbox);
    await waitFor(() =>
      expect(setContextItem).toHaveBeenCalledWith("cv-1", "skills", "sk-1", false)
    );
    const host = await screen.findByTestId("undo-notice-host");
    expect(host).toHaveTextContent("Removed Python from this CV");
    fireEvent.click(within(host).getByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(setContextItem).toHaveBeenCalledWith("cv-1", "skills", "sk-1", true)
    );
  });

  it("keeps a skill exclusion after a later Context toggle", async () => {
    mockPreviewWithExperience();
    cv.context = { mode: "all", include: [], exclude: [] };
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("context");
    fireEvent.click(screen.getByTestId("context-toggle-skills:sk-1"));
    await waitFor(() =>
      expect(setContextItem).toHaveBeenCalledWith("cv-1", "skills", "sk-1", false)
    );
    fireEvent.click(screen.getByTestId("context-toggle-experience:exp-1"));
    await waitFor(() =>
      expect(setContextItem).toHaveBeenCalledWith(
        "cv-1",
        "experience",
        "exp-1",
        false
      )
    );
    expect(cv.context?.exclude).toEqual(
      expect.arrayContaining([
        { source_key: "skills", item_id: "sk-1" },
        { source_key: "experience", item_id: "exp-1" },
      ])
    );
  });

  it("writes a group toggle as one context replacement, not N item writes", async () => {
    mockPreviewWithExperience();
    cv.context = { mode: "all", include: [], exclude: [] };
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("context");
    const before = setContext.mock.calls.length;
    fireEvent.click(
      screen.getByRole("checkbox", { name: "Include all Experience" })
    );
    await waitFor(() =>
      expect(setContext.mock.calls.length).toBe(before + 1)
    );
    expect(setContextItem).not.toHaveBeenCalled();
    const [id, selection] = setContext.mock.calls[before] as [
      string,
      { mode: string; include: unknown[]; exclude: unknown[] },
    ];
    expect(id).toBe("cv-1");
    expect(selection.mode).toBe("all");
    expect(selection.include).toEqual([]);
    expect(selection.exclude).toEqual([
      { source_key: "experience", item_id: "exp-1" },
    ]);
  });

  it("marks a pinned summary and detaches it before editing", async () => {
    fetchCv.mockResolvedValue({
      ...cv,
      context: {
        ...cv.context,
        synth_pins: { "summary:summary": "syn-s" },
      },
    });
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("configure-section-1"));
    expect(await screen.findByTestId("summary-pinned-1")).toHaveTextContent(
      "A saved version controls this summary."
    );
    expect(screen.getByTestId("summary-text-1")).toBeDisabled();
    fireEvent.click(screen.getByTestId("summary-detach-1"));
    await waitFor(() =>
      expect(detachSynthPin).toHaveBeenCalledWith(
        "cv-1",
        "summary",
        "summary"
      )
    );
  });
});
