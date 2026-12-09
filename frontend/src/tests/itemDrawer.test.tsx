import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TooltipProvider } from "@neuronection/assistant-ui";

import { ItemDrawer } from "@/features/cv/components/cv/ItemDrawer";
import type { CvSynthItem } from "@/types/cv";

function baseProps(overrides: Partial<Parameters<typeof ItemDrawer>[0]> = {}) {
  const onSave = vi.fn();
  const onResetField = vi.fn();
  const onUseSavedVersion = vi.fn();
  const onEditSavedVersion = vi.fn();
  const onSaveReusable = vi.fn().mockResolvedValue(undefined);
  const onEditInProfile = vi.fn();
  const onReload = vi.fn();
  const onKeepEditing = vi.fn();
  const onClose = vi.fn();
  const props = {
    open: true,
    onOpenChange: vi.fn(),
    sourceKey: "experience",
    itemId: "exp-1",
    itemLabel: "DevOps intern",
    row: {
      id: "exp-1",
      title: "DevOps intern",
      org: "Acme",
      start: "2025-01",
      end: "2025-12",
      description: "Built QA tooling.",
      achievements: [{ text: "Shipped the QA harness" }],
    },
    pinnedVariant: null,
    savedVariants: [],
    saveState: "idle" as const,
    saveError: "",
    conflict: false,
    onSave,
    onResetField,
    onUseSavedVersion,
    onEditSavedVersion,
    onSaveReusable,
    onEditInProfile,
    onReload,
    onKeepEditing,
    onClose,
    ...overrides,
  };
  render(
    <TooltipProvider>
      <ItemDrawer {...props} />
    </TooltipProvider>
  );
  return {
    onSave,
    onResetField,
    onUseSavedVersion,
    onEditSavedVersion,
    onEditInProfile,
    onReload,
    onKeepEditing,
    onClose,
  };
}

describe("ItemDrawer — plan 230 U2", () => {
  it("shows the experience fields with profile ownership", async () => {
    baseProps();
    expect(screen.getByTestId("item-drawer")).toBeInTheDocument();
    expect(await screen.findByTestId("item-drawer-input-title")).toHaveValue(
      "DevOps intern"
    );
    expect(await screen.findByTestId("item-drawer-input-org")).toHaveValue(
      "Acme"
    );
    expect(screen.getByTestId("item-drawer-owner-title")).toHaveTextContent(
      "Profile"
    );
    expect(screen.queryByTestId("item-drawer-reset-title")).toBeNull();
  });

  it("saves a per-field CV-local change and passes the detach flag", async () => {
    const user = userEvent.setup();
    const { onSave } = baseProps();
    fireEvent.change(await screen.findByTestId("item-drawer-input-title"), {
      target: { value: "Senior DevOps" },
    });
    await user.click(screen.getByTestId("item-drawer-save"));
    expect(onSave).toHaveBeenCalledWith(
      { title: "Senior DevOps" },
      { detach: false }
    );
  });

  it("resets a CV-local field to the profile text", () => {
    const { onResetField } = baseProps({
      override: { title: "CV title", description: "CV description" },
    });
    expect(screen.getByTestId("item-drawer-owner-title")).toHaveTextContent(
      "This CV only"
    );
    fireEvent.click(screen.getByTestId("item-drawer-reset-title"));
    expect(onResetField).toHaveBeenCalledWith("title");
  });

  it("offers only the certified head fields (no description)", async () => {
    baseProps({
      sourceKey: "certifications",
      itemId: "cert-1",
      itemLabel: "AWS SA",
      row: {
        id: "cert-1",
        title: "AWS SA",
        org: "Amazon",
        start: "2023-01",
        end: "2026-01",
        description: "should not render",
      },
    });
    expect(
      await screen.findByTestId("item-drawer-input-title")
    ).toBeInTheDocument();
    expect(screen.queryByTestId("item-drawer-field-description")).toBeNull();
    expect(screen.queryByTestId("item-drawer-bullets")).toBeNull();
  });

  it("uses issuer and date for achievements", async () => {
    baseProps({
      sourceKey: "achievements",
      itemId: "ach-1",
      itemLabel: "Dean's list",
      row: {
        id: "ach-1",
        title: "Dean's list",
        issuer: "University",
        date: "2024-06",
      },
    });
    expect(await screen.findByTestId("item-drawer-input-issuer")).toHaveValue(
      "University"
    );
    expect(await screen.findByTestId("item-drawer-input-date")).toHaveValue(
      "2024-06"
    );
  });

  it("labels a pinned saved version and detaches on the first save", async () => {
    const user = userEvent.setup();
    const pinned: CvSynthItem = {
      id: "syn-1",
      scope: "item",
      variant_key: "tailored",
      source_refs: [{ source_key: "experience", item_id: "exp-1" }],
      source_state: [],
      payload: {
        description: "Pinned description",
        achievements: [{ text: "Pinned bullet" }],
      },
      voice: { language: "en" },
      status: "active",
      source: "manual",
      verified: true,
      stale: false,
      orphaned: false,
    };
    const { onSave } = baseProps({ pinnedVariant: pinned, savedVariants: [pinned] });
    expect(screen.getByTestId("item-drawer-owner-description")).toHaveTextContent(
      "Saved version"
    );
    expect(screen.getByTestId("item-drawer").textContent).toContain(
      "Editing detaches a copy"
    );
    fireEvent.change(await screen.findByTestId("item-drawer-input-title"), {
      target: { value: "Detached title" },
    });
    await user.click(screen.getByTestId("item-drawer-save"));
    expect(onSave).toHaveBeenCalledWith(
      { title: "Detached title" },
      { detach: true }
    );
  });

  it("recomputes the pending patch on Retry instead of re-sending a stale one", async () => {
    const user = userEvent.setup();
    const { onSave } = baseProps({ saveState: "error", saveError: "boom" });
    expect(screen.getByTestId("item-drawer-error")).toHaveTextContent("boom");
    fireEvent.change(await screen.findByTestId("item-drawer-input-title"), {
      target: { value: "Retried title" },
    });
    await user.click(screen.getByTestId("item-drawer-retry"));
    expect(onSave).toHaveBeenCalledWith(
      { title: "Retried title" },
      { detach: false }
    );
  });

  it("shows the server state and keeps editing on request", () => {
    const { onReload, onKeepEditing } = baseProps({
      saveState: "error",
      conflict: true,
      conflictServerTitle: "Server title",
      conflictServerDate: "4 Sep 2026, 10:00",
    });
    expect(screen.getByTestId("item-drawer-conflict")).toHaveTextContent(
      "This CV changed in another tab"
    );
    expect(screen.getByTestId("item-drawer-conflict-server")).toHaveTextContent(
      "Server title"
    );
    fireEvent.click(screen.getByTestId("item-drawer-keep"));
    expect(onKeepEditing).toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("item-drawer-reload"));
    expect(onReload).toHaveBeenCalled();
  });

  it("caps the bullet editor at the section's print cap", () => {
    const achievements = Array.from({ length: 12 }, (_, index) => ({
      text: `Bullet ${index + 1}`,
    }));
    baseProps({
      maxBullets: 8,
      row: {
        id: "exp-1",
        title: "DevOps intern",
        org: "Acme",
        achievements,
      },
    });
    expect(
      screen.getByText("Up to 8 bullets print on this CV.")
    ).toBeInTheDocument();
    expect(screen.queryByTestId("item-drawer-bullet-8")).toBeNull();
    expect(screen.getByTestId("item-drawer-bullet-7")).toBeInTheDocument();
    expect(screen.getByTestId("item-drawer-add-bullet")).toBeDisabled();
  });

  it("asks before resetting a field owned by a saved version", async () => {
    const user = userEvent.setup();
    const pinned: CvSynthItem = {
      id: "syn-1",
      scope: "item",
      variant_key: "tailored",
      source_refs: [{ source_key: "experience", item_id: "exp-1" }],
      source_state: [],
      payload: {
        description: "Pinned description",
        achievements: [{ text: "Pinned bullet" }],
      },
      voice: { language: "en" },
      status: "active",
      source: "manual",
      verified: true,
      stale: false,
      orphaned: false,
    };
    const { onResetField } = baseProps({
      pinnedVariant: pinned,
      savedVariants: [pinned],
    });
    const reset = screen.getByTestId("item-drawer-reset-description");
    expect(reset).toHaveTextContent("Reset — detaches saved version");
    await user.click(reset);
    expect(screen.getByText("Detach the saved version?")).toBeInTheDocument();
    expect(onResetField).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    await user.click(
      within(dialog).getByRole("button", {
        name: "Reset — detaches saved version",
      })
    );
    expect(onResetField).toHaveBeenCalledWith("description");
  });

  it("warns before opening the profile editor", async () => {
    const user = userEvent.setup();
    const { onEditInProfile } = baseProps();
    await user.click(screen.getByTestId("item-drawer-edit-profile"));
    expect(
      screen.getByText("Changes here apply to every CV that uses this profile item.")
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open profile" }));
    expect(onEditInProfile).toHaveBeenCalled();
  });

  it("uses a saved version on this CV", () => {
    const pinned: CvSynthItem = {
      id: "syn-1",
      scope: "item",
      variant_key: "tailored",
      source_refs: [{ source_key: "experience", item_id: "exp-1" }],
      source_state: [],
      payload: { description: "Pinned description" },
      voice: { language: "en" },
      status: "active",
      source: "manual",
      verified: true,
      stale: false,
      orphaned: false,
    };
    const { onUseSavedVersion } = baseProps({ savedVariants: [pinned] });
    fireEvent.click(screen.getByTestId("item-drawer-use-version-syn-1"));
    expect(onUseSavedVersion).toHaveBeenCalledWith("syn-1");
  });

  it("opens a new saved version editor when asked", () => {
    const onNewSavedVersion = vi.fn();
    baseProps({ onNewSavedVersion });
    fireEvent.click(screen.getByTestId("item-drawer-new-version"));
    expect(onNewSavedVersion).toHaveBeenCalled();
  });

  it("keeps the footer opaque and its last action reachable", async () => {
    baseProps();
    const footer = await screen.findByTestId("item-drawer-footer");
    expect(footer.className).toContain("bg-[var(--as-surface-raised)]");
    expect(screen.getByTestId("item-drawer-save")).toBeInTheDocument();
  });
});
