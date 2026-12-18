# CI permissions and publishing job record

Document which workflows and jobs may publish artifacts or access secrets, the
protected environments they require, and their minimum permissions.

- Workflow file: `.github/workflows/ci.yml`
- Publishing job: `build-and-publish`
- Required environment: `production-publish` (reviewers: X, Y)
- Minimal permissions:
  - `contents: read`
  - `id-token: write`, only in the publishing job that uses the environment
  - `packages: write`, only in the publishing job, which runs only on the protected branch
- Approval process:
  - The PR is reviewed by owners listed in `CODEOWNERS`.
  - The publishing job runs only after a protected-branch merge or an explicit
    environment approval.
- Evidence required for publish:
  - artifact checksum
  - changelog entry
  - release owner acknowledgment
