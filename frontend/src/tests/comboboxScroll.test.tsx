import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { ComboboxMultiField } from "@/features/cv/components/cv/formPrimitives";

describe("combobox listbox scroll contract", () => {
  it("bounds and contains the library listbox inside the popover", () => {
    const css = readFileSync(join(__dirname, "..", "index.css"), "utf8");
    const rule = css.match(
      /\[data-as="combobox-panel"\] \[role="listbox"\]\s*\{[^}]*\}/s
    )?.[0];
    expect(rule).toBeTruthy();
    expect(rule).toContain("max-height: min(15rem,");
    expect(rule).toContain("overscroll-behavior: contain;");
  });

  it("renders the long option list inside a scrollable listbox", async () => {
    const options = Array.from({ length: 40 }, (_, index) => ({
      value: `skill-${index}`,
      label: `Skill ${index}`,
    }));
    render(
      <ComboboxMultiField
        label="Skills"
        values={[]}
        onChange={() => {}}
        options={options}
      />
    );
    fireEvent.click(screen.getByRole("combobox", { name: "Skills" }));
    const listbox = await screen.findByRole("listbox");
    expect(listbox.className).toContain("overflow-y-auto");
    expect(listbox.className).toContain("max-h-60");
  });
});
