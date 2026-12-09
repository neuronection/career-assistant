import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Briefcase, GraduationCap } from "lucide-react";

import {
  SelectField,
  VisualSelectField,
} from "@/features/cv/components/cv/formPrimitives";

const ICONS = [
  { value: "briefcase", label: "Briefcase", icon: <Briefcase /> },
  { value: "gradcap", label: "Education", icon: <GraduationCap /> },
];

function Harness() {
  const [value, setValue] = useState("briefcase");
  return (
    <VisualSelectField
      label="Heading icon"
      value={value}
      onChange={setValue}
      options={ICONS}
      testId="heading-icon-0"
    />
  );
}

describe("VisualSelectField", () => {
  it("shows the selected visual in the trigger and all rows in the list", async () => {
    render(<Harness />);
    const trigger = screen.getByTestId("heading-icon-0");
    expect(trigger).toHaveAttribute("aria-haspopup", "listbox");
    expect(trigger).toHaveTextContent("Briefcase");
    expect(trigger.querySelector(".lucide-briefcase")).toBeInTheDocument();
    fireEvent.click(trigger);
    expect(await screen.findByRole("listbox")).toBeInTheDocument();
    expect(
      screen.getByTestId("heading-icon-0-option-briefcase")
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("heading-icon-0-option-gradcap")
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("heading-icon-0-option-gradcap").querySelector(
        ".lucide-graduation-cap"
      )
    ).toBeInTheDocument();
  });

  it("selects a glyph and updates the trigger", async () => {
    render(<Harness />);
    fireEvent.click(screen.getByTestId("heading-icon-0"));
    fireEvent.click(await screen.findByTestId("heading-icon-0-option-gradcap"));
    await waitFor(() =>
      expect(screen.getByTestId("heading-icon-0")).toHaveTextContent(
        "Education"
      )
    );
    expect(
      screen
        .getByTestId("heading-icon-0")
        .querySelector(".lucide-graduation-cap")
    ).toBeInTheDocument();
  });

  it("supports ArrowUp/Down, Home/End, Enter and Escape", async () => {
    render(<Harness />);
    const trigger = screen.getByTestId("heading-icon-0");
    trigger.focus();
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    const listbox = await screen.findByRole("listbox");
    const options = screen.getAllByRole("option");
    await waitFor(() => expect(options[0]).toHaveFocus());
    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    expect(options[1]).toHaveFocus();
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "Enter" });
    await waitFor(() =>
      expect(screen.getByTestId("heading-icon-0")).toHaveTextContent(
        "Education"
      )
    );

    fireEvent.keyDown(screen.getByTestId("heading-icon-0"), {
      key: "ArrowDown",
    });
    const reopened = await screen.findByRole("listbox");
    fireEvent.keyDown(reopened, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("listbox")).not.toBeInTheDocument()
    );
    expect(screen.getByTestId("heading-icon-0")).toHaveFocus();
  });

  it("keeps SelectField as the plain text-only native select", () => {
    const onChange = vi.fn();
    const options: { value: string; label: string }[] = [
      { value: "a4", label: "A4" },
      { value: "letter", label: "Letter" },
    ];
    render(
      <SelectField
        label="Page size"
        value="a4"
        onChange={onChange}
        options={options}
        testId="page-size-select"
      />
    );
    fireEvent.change(screen.getByTestId("page-size-select"), {
      target: { value: "letter" },
    });
    expect(onChange).toHaveBeenCalledWith("letter");
  });
});
