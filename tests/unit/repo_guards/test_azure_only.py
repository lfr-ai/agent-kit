"""Azure is the only cloud provider the repository supports.

Adding another cloud is a deliberate capability change, so this guard stops
AWS, Google Cloud and multi-cloud IaC references from drifting back into
guidance, templates, runtime code, tests, documentation or generated output.
Credential paths such as ``~/.aws/`` stay allowed because deny lists protect
them defensively; other deliberate mentions are listed in ``_ALLOWED_TERMS``.
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_THIS_FILE = Path(__file__).resolve()
# File opens wait on on-access malware scanning, so reads overlap in threads.
_READERS = 16
# Only caches, installs and build output are pruned; generated projections are
# scanned too, so stale output cannot reintroduce another provider.
_SKIPPED_DIRECTORIES = frozenset(
    {
        ".apm-local",
        ".git",
        ".hypothesis",
        ".import_linter_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "apm_modules",
        "build",
        "dist",
        "htmlcov",
        "node_modules",
    }
)
# History records removed providers; lockfiles name third-party packages.
_SKIPPED_FILES = frozenset({"CHANGELOG.md", "bun.lock", "uv.lock"})
# Provider names the guard detects; cspell:ignore cdktf crossplane pulumi vercel
_NON_AZURE = re.compile(
    r"(?<![.\w])aws(?![a-z])|amazon|boto3|botocore|\bgcp\b|\bgcs\b|\bgcloud\b"
    r"|google[ .-]cloud|google-github-actions|\bgke\b|cloud run|bigquery"
    r"|vertex[ _-]?ai|\bgemini\b|firebase"
    r"|bedrock|sagemaker|\bsqs\b|dynamodb|\beks\b|\becr\b|cloudfront|route ?53"
    r"|\bs3(?:[- ](?:api|backend|bucket|compatible|storage)|://)|fargate"
    r"|opentofu|\btofu\b|pulumi|\bcdk(?:tf)?\b|cloudformation|samconfig"
    r"|crossplane|apigee|oracle cloud|alibaba|digitalocean|linode|hetzner"
    r"|ibm cloud|heroku|vercel|netlify|cloudflare|fly\.io",
    re.IGNORECASE,
)
# Each exemption names a file whose mention protects or rejects that provider.
_ALLOWED_TERMS = {
    # The write guard asks before agents edit any runtime's instruction file or
    # rewrite a Terraform-compatible provider lock.
    "packages/shared/.apm/hooks/scripts/git-guard.policy": frozenset(
        {"gemini", "tofu"}
    ),
    "tests/unit/repo_guards/test_tooling_write_policy.py": frozenset({"tofu"}),
    # Runtime tests prove other providers' model selectors are rejected.
    "tests/unit/runtime/test_ai.py": frozenset(
        {"bedrock", "gemini", "sagemaker", "vertex_ai"}
    ),
    "tests/unit/runtime/test_retrieval_models.py": frozenset(
        {"amazon", "bedrock", "gemini", "vertex_ai"}
    ),
    "tests/unit/runtime/test_validation.py": frozenset(
        {"bedrock", "gemini", "sagemaker", "vertex_ai"}
    ),
}


def _scanned_files() -> list[Path]:
    """Return every repository file except caches, build output and lockfiles."""
    found: list[Path] = []
    for folder, folders, files in _ROOT.walk():
        folders[:] = [name for name in folders if name not in _SKIPPED_DIRECTORIES]
        found.extend(folder / name for name in files)
    return sorted(
        path
        for path in found
        if path != _THIS_FILE
        and path.relative_to(_ROOT).as_posix() not in _SKIPPED_FILES
    )


def _terms(path: Path) -> list[tuple[int, str]]:
    """Return ``(line, term)`` for each non-Azure provider term in ``path``."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    return [
        (number, match.group(0).lower())
        for number, line in enumerate(text.splitlines(), start=1)
        for match in _NON_AZURE.finditer(line)
    ]


def test_repository_names_no_other_cloud_provider() -> None:
    findings = []
    paths = _scanned_files()
    with ThreadPoolExecutor(max_workers=_READERS) as pool:
        for path, terms in zip(paths, pool.map(_terms, paths), strict=True):
            relative = path.relative_to(_ROOT).as_posix()
            allowed = _ALLOWED_TERMS.get(relative, frozenset())
            findings.extend(
                f"{relative}:{number}: {term}"
                for number, term in terms
                if term not in allowed
            )
    assert findings == []


def test_every_exemption_is_still_used() -> None:
    unused: dict[str, list[str]] = {}
    for name, terms in _ALLOWED_TERMS.items():
        path = _ROOT / name
        found = {term for _, term in _terms(path)} if path.is_file() else set()
        if terms - found:
            unused[name] = sorted(terms - found)
    assert unused == {}


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("Deploy with aws-actions/configure-aws-credentials.", True),
        ("Store state in an S3 bucket.", True),
        ("Use S3-compatible storage or s3://logs.", True),
        ("Host the SPA on Vercel or Cloudflare.", True),
        ("Scale Azure AI Search from S1 to S3.", False),
        ("Run on Google Cloud Run.", True),
        ("Pin OpenTofu or Pulumi.", True),
        ("Route model calls through Amazon Bedrock.", True),
        ("Import boto3 or google.cloud.storage.", True),
        ("Run gcloud run deploy via google-github-actions/auth.", True),
        ("Synthesize with CDK or cdktf into samconfig.toml.", True),
        ("Push to ECR, run on EKS behind CloudFront and Route 53.", True),
        ("Host the SPA on Firebase.", True),
        ("Deny reads of ~/.aws/credentials.", False),
        ("Use Google-style docstrings and draws from laws.", False),
        ("Deploy to Azure Container Apps with Bicep.", False),
    ],
)
def test_detector_flags_providers_but_not_credential_paths(
    text: str, flagged: bool
) -> None:
    assert bool(_NON_AZURE.search(text)) is flagged
