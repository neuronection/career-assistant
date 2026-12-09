import { beforeEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { TooltipProvider } from "@neuronection/assistant-ui";

import {
  fetchContextSources,
  openInspectorTab,
  patchCv,
  preview,
  previewCv,
  resetCvStudioMocks,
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

const profileSources = {
  sources: [
    {
      key: "experience",
      label: "Experience",
      description: "Roles",
      items: [{ item_id: "exp-1", label: "DevOps intern", detail: "Acme" }],
    },
    {
      key: "projects",
      label: "Projects",
      description: "Projects",
      items: [{ item_id: "prj-1", label: "PWA", detail: "Side project" }],
    },
    {
      key: "interests",
      label: "Interests",
      description: "Interests",
      items: [],
    },
  ],
};

beforeEach(resetCvStudioMocks);

describe("CvBuilder — section card layout", () => {
  it("keeps compact action buttons with a 44px hit area and a full-width title", async () => {
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("add-section-button"));
    fireEvent.click(await screen.findByTestId("add-block-items"));
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    const card = await screen.findByTestId("section-card-2");
    const title = within(card).getByLabelText("Section title");
    expect(title.className).toContain("min-w-0");
    expect(title.className).toContain("flex-1");
    fireEvent.change(title, {
      target: { value: "Professional Experience" },
    });
    expect(title).toHaveValue("Professional Experience");
    const hide = screen.getByTestId("section-hide-2");
    expect(hide.className).toContain("h-8");
    expect(hide.className).toContain("w-8");
    expect(hide.className).toContain("relative");
    expect(hide.className).toContain("after:-inset-1.5");
    expect(screen.getByTestId("section-menu-2").className).toContain("h-8");
    expect(screen.getByTestId("configure-section-2").className).toContain("h-8");
    expect(screen.getByTestId("section-summary-2")).toHaveAttribute("title");
  });
});

describe("CvBuilder — visual selects", () => {
  it("picks a heading glyph and a date sample from visual rows", async () => {
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("add-section-button"));
    fireEvent.click(await screen.findByTestId("add-block-items"));
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("configure-section-2"));

    const iconTrigger = await screen.findByTestId("heading-icon-2");
    expect(iconTrigger).toHaveTextContent("Template default");
    fireEvent.click(iconTrigger);
    expect(
      await screen.findByTestId("heading-icon-2-option-gradcap")
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("heading-icon-2-option-gradcap"));
    await waitFor(() => {
      const blocks =
        patchCv.mock.calls[patchCv.mock.calls.length - 1][1].working_content
          .blocks;
      expect(blocks[2].props.icon).toBe("gradcap");
    }, { timeout: 3000 });

    const date = screen.getByTestId("date-format-2");
    expect(date).toHaveTextContent("Jun 2024");
    fireEvent.click(date);
    expect(
      await screen.findByTestId("date-format-2-option-eu")
    ).toHaveTextContent("06/2024");
    fireEvent.click(screen.getByTestId("date-format-2-option-eu"));
    await waitFor(() => {
      const blocks =
        patchCv.mock.calls[patchCv.mock.calls.length - 1][1].working_content
          .blocks;
      expect(blocks[2].props.date_format).toBe("eu");
    }, { timeout: 3000 });
    expect(screen.getByTestId("date-format-2")).toHaveTextContent("06/2024");
  });

  it("renders skill-display samples in the visual select", async () => {
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("add-section-button"));
    fireEvent.click(await screen.findByTestId("add-block-skills"));
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("configure-section-2"));
    const display = await screen.findByTestId("skills-display-2");
    expect(display).toHaveTextContent("Chips");
    expect(display.querySelector("[aria-hidden]")).toBeInTheDocument();
    fireEvent.click(display);
    const grouped = await screen.findByTestId("skills-display-2-option-grouped");
    expect(grouped.querySelector("[aria-hidden]")).toBeInTheDocument();
    fireEvent.click(grouped);
    await waitFor(() => {
      const blocks =
        patchCv.mock.calls[patchCv.mock.calls.length - 1][1].working_content
          .blocks;
      expect(blocks[2].props.display).toBe("grouped");
    }, { timeout: 3000 });
  });
});

describe("CvBuilder — section disclosure icon", () => {
  it("shows a configure icon collapsed and a collapse chevron expanded", async () => {
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    const button = screen.getByTestId("configure-section-0");
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button.querySelector(".lucide-settings2")).toBeInTheDocument();
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(button.querySelector(".lucide-chevron-down")).toBeInTheDocument();
    expect(button).toHaveAttribute("aria-label", "Collapse");
  });
});

describe("CvBuilder — section card layout", () => {
  it("shows an empty-items hint when nothing is included", async () => {
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    fireEvent.click(screen.getByTestId("add-section-button"));
    fireEvent.click(await screen.findByTestId("add-block-items"));
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    expect(await screen.findByTestId("section-empty-items-2")).toHaveTextContent(
      "No items included — include them in Context."
    );
  });
});

describe("CvBuilder — suggested sections", () => {
  it("suggests a source with items but no block and adds the right block", async () => {
    fetchContextSources.mockResolvedValue(profileSources);
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    const suggestion = await screen.findByTestId("suggest-projects");
    expect(suggestion).toHaveTextContent("Add Projects");
    expect(suggestion).toHaveTextContent("1 item");
    fireEvent.click(suggestion);
    await waitFor(() => expect(patchCv).toHaveBeenCalled());
    const body = patchCv.mock.calls[patchCv.mock.calls.length - 1][1] as {
      working_content: { blocks: { kind: string; props: Record<string, unknown> }[] };
    };
    const added = body.working_content.blocks.find(
      (block) => block.kind === "items" && block.props.source_key === "projects"
    );
    expect(added?.props.title).toBe("Projects");
  });

  it("does not suggest an empty source", async () => {
    fetchContextSources.mockResolvedValue(profileSources);
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    expect(await screen.findByTestId("suggest-projects")).toBeInTheDocument();
    expect(screen.queryByTestId("suggest-interests")).toBeNull();
  });

  it("does not suggest a source that already has a block", async () => {
    fetchContextSources.mockResolvedValue(profileSources);
    previewCv.mockResolvedValue({
      ...preview,
      blocks: [
        { kind: "header" },
        { kind: "summary" },
        { kind: "items", props: { source_key: "projects", title: "Projects" } },
      ],
    });
    renderBuilder();
    await screen.findByTestId("preview-frame");
    await openInspectorTab("sections");
    await screen.findByTestId("section-card-2");
    expect(screen.queryByTestId("suggest-projects")).toBeNull();
  });
});
