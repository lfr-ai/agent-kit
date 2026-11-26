import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { THEME_STORAGE_KEY, ThemeToggle } from "./theme-toggle";

describe("ThemeToggle", () => {
  it("stores an explicit theme and clears the override for system", async () => {
    const user = userEvent.setup();
    render(<ThemeToggle />);
    const select = screen.getByRole("combobox", { name: "Color theme" });
    expect(select).toHaveValue("system");

    await user.selectOptions(select, "dark");
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    await user.selectOptions(select, "system");
    expect(document.documentElement).not.toHaveAttribute("data-theme");
  });
});
