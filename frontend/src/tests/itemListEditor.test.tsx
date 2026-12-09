import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { ItemListEditor } from "@/features/cv/components/cv/ItemListEditor";

const rows = [
  { id: "a", label: "Alpha", detail: "Role A" },
  { id: "b", label: "Beta", detail: "Role B", stale: true },
  { id: "c", label: "Gamma" },
];

describe("ItemListEditor — plan 230 U1/U3", () => {
  it("renders the persisted order first, then the remainder", () => {
    render(
      <ItemListEditor
        rows={rows}
        order={["c", "missing"]}
        onReorder={vi.fn()}
        testIdPrefix="section-item-0"
      />
    );
    const items = screen
      .getAllByTestId(/section-item-0-row-/)
      .map((row) => row.getAttribute("data-testid"));
    expect(items).toEqual([
      "section-item-0-row-c",
      "section-item-0-row-a",
      "section-item-0-row-b",
    ]);
    expect(screen.getByTestId("section-item-0-stale-b")).toHaveTextContent(
      "(profile changed)"
    );
  });

  it("removes an item through the caller's context exclude", () => {
    const onRemove = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={vi.fn()}
        onRemove={onRemove}
        testIdPrefix="section-item-0"
      />
    );
    fireEvent.click(screen.getByTestId("section-item-0-remove-b"));
    expect(onRemove).toHaveBeenCalledWith("b");
  });

  it("opens the item drawer from Edit", () => {
    const onEdit = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={vi.fn()}
        onEdit={onEdit}
        testIdPrefix="section-item-0"
      />
    );
    fireEvent.click(screen.getByTestId("section-item-0-edit-a"));
    expect(onEdit).toHaveBeenCalledWith("a");
  });

  it("opens the item drawer from the row label", () => {
    const onEdit = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={vi.fn()}
        onEdit={onEdit}
        testIdPrefix="section-item-0"
      />
    );
    fireEvent.click(screen.getByTestId("section-item-0-open-a"));
    expect(onEdit).toHaveBeenCalledWith("a");
  });

  it("reorders with the up/down buttons and announces the move", () => {
    const onReorder = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={onReorder}
        testIdPrefix="section-item-0"
      />
    );
    fireEvent.click(screen.getByTestId("section-item-0-down-a"));
    expect(onReorder).toHaveBeenCalledWith(["b", "a", "c"]);
    expect(screen.getByTestId("section-item-0-status")).toHaveTextContent(
      "Alpha moved to position 2"
    );
    fireEvent.click(screen.getByTestId("section-item-0-up-c"));
    expect(onReorder).toHaveBeenLastCalledWith(["a", "c", "b"]);
  });

  it("reorders with keyboard Home/End on the drag handle", () => {
    const onReorder = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={onReorder}
        testIdPrefix="section-item-0"
      />
    );
    fireEvent.keyDown(screen.getByTestId("section-item-0-handle-a"), {
      key: "End",
    });
    expect(onReorder).toHaveBeenCalledWith(["b", "c", "a"]);
    fireEvent.keyDown(screen.getByTestId("section-item-0-handle-c"), {
      key: "Home",
    });
    expect(onReorder).toHaveBeenLastCalledWith(["c", "a", "b"]);
  });

  it("drops a dragged row on its target", () => {
    const onReorder = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={onReorder}
        testIdPrefix="section-item-0"
      />
    );
    const dataTransfer = { effectAllowed: "", setData: vi.fn() };
    fireEvent.dragStart(screen.getByTestId("section-item-0-row-a"), {
      dataTransfer,
    });
    fireEvent.dragOver(screen.getByTestId("section-item-0-row-c"), {
      dataTransfer,
    });
    fireEvent.drop(screen.getByTestId("section-item-0-row-c"), {
      dataTransfer,
    });
    expect(onReorder).toHaveBeenCalledWith(["b", "a", "c"]);
  });

  it("uses a real checkbox in selection mode", () => {
    const onCheckedChange = vi.fn();
    render(
      <ItemListEditor
        rows={rows}
        onReorder={vi.fn()}
        checked={new Set(["a"])}
        onCheckedChange={onCheckedChange}
        checkboxLabel={(row) => `Include ${row.label} on this CV`}
        testIdPrefix="skills"
      />
    );
    const checkbox = screen.getByTestId("skills-check-b");
    expect(checkbox).toHaveAttribute("type", "checkbox");
    expect(checkbox).not.toHaveAttribute("role", "switch");
    fireEvent.click(checkbox);
    expect(onCheckedChange).toHaveBeenCalledWith("b", true);
    expect(screen.queryByTestId("skills-remove-b")).toBeNull();
  });

  it("wraps item actions instead of clipping them in a narrow row", () => {
    render(
      <ItemListEditor
        rows={rows}
        onReorder={vi.fn()}
        onEdit={vi.fn()}
        onRemove={vi.fn()}
        testIdPrefix="section-item-0"
      />
    );
    const row = screen.getByTestId("section-item-0-row-a");
    expect(row.className).toContain("ca-list-row");
    expect(row.className).toContain("min-w-0");
    expect(screen.getByTestId("section-item-0-editor").className).toContain(
      "overflow-hidden"
    );
    expect(
      screen.getByTestId("section-item-0-order-a").className
    ).toContain("ca-order-cluster");
    expect(screen.getByTestId("section-item-0-remove-a")).toBeInTheDocument();
    const cluster = row.querySelector(".ca-row-actions");
    expect(cluster).toBeTruthy();
    expect(cluster).toContainElement(screen.getByTestId("section-item-0-edit-a"));
    expect(cluster).toContainElement(screen.getByTestId("section-item-0-order-a"));
    expect(cluster).toContainElement(
      screen.getByTestId("section-item-0-remove-a")
    );
  });

  it("groups rows by category while keeping the flat order", () => {
    render(
      <ItemListEditor
        rows={[
          { id: "sql", label: "SQL", detail: "Data" },
          { id: "figma", label: "Figma", detail: "Design" },
          { id: "python", label: "Python", detail: "Data" },
        ]}
        onReorder={vi.fn()}
        groupBy={(row) => row.detail}
        testIdPrefix="skills"
      />
    );
    expect(screen.getAllByTestId("skills-group-Data").length).toBeGreaterThan(0);
    expect(screen.getByTestId("skills-group-Design")).toBeInTheDocument();
    expect(screen.getAllByTestId("skills-group-Data")[0]).toHaveTextContent(
      "Data"
    );
  });
});
