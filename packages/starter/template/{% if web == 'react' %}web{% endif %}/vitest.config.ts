// Two projects: pure logic in Node (no DOM by accident) and components in a DOM
// emulator. Both inherit aliases and plugins from vite.config.ts.
import { defineConfig, mergeConfig } from "vitest/config";
import viteConfig from "./vite.config.ts";

// Doubles the 5 s default to give DOM tests headroom on shared CI.
const TEST_TIMEOUT_MS = 10_000;

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      // Fresh mocks and stubs in every test; no leaked state between tests.
      restoreMocks: true,
      unstubGlobals: true,
      unstubEnvs: true,
      testTimeout: TEST_TIMEOUT_MS,
      // Deterministic output across machines.
      env: { TZ: "UTC" },
      projects: [
        {
          extends: true,
          test: {
            name: "unit",
            include: ["src/**/*.test.ts"],
          },
        },
        {
          extends: true,
          test: {
            name: "dom",
            environment: "jsdom",
            include: ["src/**/*.test.tsx"],
            // Adds matchers and cleanup.
            setupFiles: ["./src/test/setup.ts"],
          },
        },
      ],
    },
  }),
);
