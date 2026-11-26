// Runs before every DOM test file: matchers, cleanup and fresh storage.
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  // Required because globals: false disables Testing Library's automatic cleanup.
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
});
