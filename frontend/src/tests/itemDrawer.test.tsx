import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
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
  const onRetry = vi.fn();
  const onReload = vi.fn();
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
    onRetry,
    onReload,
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
    onRetry,
    onReload,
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

  it("shows Not saved — Retry on a failed save", () => {
    const { onRetry } = baseProps({ saveState: "error", saveError: "boom" });
    expect(screen.getByTestId("item-drawer-error")).toHaveTextContent("boom");
    fireEvent.click(screen.getByTestId("item-drawer-retry"));
    expect(onRetry).toHaveBeenCalled();
  });

  it("shows the conflict banner and reloads deliberately", () => {
    const { onReload } = baseProps({ saveState: "error", conflict: true });
    expect(screen.getByTestId("item-drawer-conflict")).toHaveTextContent(
      "This CV changed in another tab"
    );
    fireEvent.click(screen.getByTestId("item-drawer-reload"));
    expect(onReload).toHaveBeenCalled();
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
