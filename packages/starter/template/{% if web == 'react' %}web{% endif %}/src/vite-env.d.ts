// Build-time values. Vite exposes only VITE_-prefixed variables to client code,
// and every exposed value is public. Deployed environments use the runtime
// /config.json instead.
/// <reference types="vite/client" />

interface ViteTypeOptions {
  // Makes unknown import.meta.env keys a type error instead of 'any'.
  strictImportMetaEnv: unknown;
}

interface ImportMetaEnv {
  // Optional; main.tsx falls back to /config.json when it is unset.
  readonly VITE_CONFIG_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
