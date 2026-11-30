---
description: Apply to browser application source.
applyTo: "**/src/**/*.ts,**/src/**/*.tsx,**/src/**/*.js,**/src/**/*.jsx"
---

# Frontend code

- Organize code by feature; reuse shared primitives and do not import another feature's internals.
- Keep one API client module that owns base URL, credentials mode, timeouts, and error mapping; keep provider details
  outside domain code.
- Separate remote server state from transient UI state, and give each state one owner.
- Never render untrusted HTML without sanitization; avoid `innerHTML` and equivalent escape hatches.
- Prefer secure cookie flows over tokens in web storage; never log credentials or personal data to the console.
- Lazy-load routes and heavy components, and keep server-only code out of the browser bundle.
- Use the `kit-react-feature` skill for feature implementation.
