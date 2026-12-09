import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { SkillsManager } from "@/features/cv/components/cv/SkillsManager";

const skills = [
  { id: "python", label: "Python", detail: "Programming" },
  { id: "sql", label: "SQL", detail: "Programming" },
  { id: "figma", label: "Figma", detail: "Design" },
];

function renderManager(overrides: Partial<Parameters<typeof SkillsManager>[0]> = {}) {
  const onToggle = vi.fn();
  const onReorder = vi.fn();
  const onClearSubset = vi.fn();
  render(
    <SkillsManager
      skills={skills}
      included={new Set(["python", "sql", "figma"])}
      order={[]}
      selectedSubset={[]}
      maxItems={18}
      onToggle={onToggle}
      onReorder={onReorder}
      onClearSubset={onClearSubset}
      {...overrides}
    />
  );
  return { onToggle, onReorder, onClearSubset };
}

describe("SkillsManager — plan 230 U3", () => {
  it("unchecks and checks skills through the per-item toggle", () => {
    const { onToggle } = renderManager();
    fireEvent.click(screen.getByTestId("skills-check-figma"));
    expect(onToggle).toHaveBeenCalledWith("figma", false);
    fireEvent.click(screen.getByTestId("skills-check-python"));
    expect(onToggle).toHaveBeenCalledWith("python", false);
  });

  it("reorders the whole selection, not a subset", () => {
    const { onReorder } = renderManager();
    fireEvent.click(screen.getByTestId("skills-down-python"));
    expect(onReorder).toHaveBeenCalledWith(["sql", "python", "figma"]);
  });

  it("groups by category while keeping one list", () => {
    renderManager();
    expect(screen.getByTestId("skills-group-Programming")).toBeInTheDocument();
    expect(screen.getByTestId("skills-group-Design")).toBeInTheDocument();
  });

  it("shows the AI subset banner and clears the subset", () => {
    const { onClearSubset } = renderManager({
      selectedSubset: ["python"],
    });
    expect(screen.getByTestId("skills-ai-subset-banner")).toHaveTextContent(
      "This section uses an AI-selected subset."
    );
    fireEvent.click(screen.getByTestId("skills-manage-all"));
    expect(onClearSubset).toHaveBeenCalled();
  });

  it("explains the 40-item ceiling instead of offering a dead raise", () => {
    const many = Array.from({ length: 45 }, (_, index) => ({
      id: `skill-${index}`,
      label: `Skill ${index}`,
      detail: "Programming",
    }));
    renderManager({ skills: many, included: new Set(), maxItems: 40 });
    expect(screen.getByTestId("skills-max-hint")).toHaveTextContent(
      "40 is the maximum per section — split into two sections."
    );
  });

  it("uses checkboxes with an accessible include label", () => {
    renderManager();
    expect(
      screen.getByRole("checkbox", { name: "Include Figma on this CV" }),
    ).toBeInTheDocument();
  });

  it("lets the skill name toggle inclusion through a labelled 44px target", () => {
    const { onToggle } = renderManager();
    const label = screen.getByTestId("skills-label-figma");
    const target = label.closest("label");
    expect(target).toBeTruthy();
    expect(target!.className).toContain("min-h-11");
    expect(screen.getByTestId("skills-check-figma").id).toBe(
      target!.getAttribute("for")
    );
    fireEvent.click(target!);
    expect(onToggle).toHaveBeenCalledWith("figma", false);
  });

  it("shows the category once, as the group heading", () => {
    renderManager();
    expect(
      screen.getByTestId("skills-row-python"),
    ).not.toHaveTextContent("Programming");
    expect(screen.getByTestId("skills-row-python")).toHaveTextContent("Python");
  });

  it("keeps the skill label readable in the narrow rail", () => {
    renderManager();
    const label = screen.getByTestId("skills-label-python");
    expect(label).toHaveAttribute("title", "Python");
    expect(label.className).toContain("line-clamp-2");
    expect(screen.getByTestId("skills-editor").className).toContain(
      "overflow-hidden"
    );
    expect(screen.getByTestId("skills-row-python").className).toContain(
      "ca-list-row"
    );
    expect(
      screen.getByTestId("skills-row-python").querySelector(".ca-list-label")
    ).toBeInTheDocument();
    expect(screen.getByTestId("skills-order-python")).toBeInTheDocument();
  });

  it("keeps a label floor and wraps the order cluster instead of shrinking", () => {
    const css = readFileSync(join(__dirname, "..", "index.css"), "utf8");
    const labelRule = css.match(
      /\.ca-skills-manager \.ca-list-label\s*\{[^}]*\}/s
    )?.[0];
    expect(labelRule).toContain("min-width: 6rem");
    expect(labelRule).toContain("word-break: normal");
    expect(labelRule).toContain("overflow-wrap: break-word");
    const rowRule = css.match(
      /\.ca-skills-manager \.ca-list-row\s*\{[^}]*\}/s
    )?.[0];
    expect(rowRule).toContain("flex-wrap: wrap");
    expect(rowRule).not.toContain("flex-wrap: nowrap");
  });
});
