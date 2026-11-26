# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Check a LiteLLM proxy config or a resolved compose file exported as JSON.

Input: one JSON document from a file path or ``-`` for standard input.

- LiteLLM config (top-level ``model_list``): convert the YAML first, for
  example with PyYAML or yq. Findings: credential fields whose value is not an
  ``os.environ/`` reference, string values that look like provider keys,
  deployments without a positive timeout when no global timeout is set, model
  routes outside the Azure allow-list (``azure/``, ``azure_ai/``, and
  ``openai/`` against an Azure v1 endpoint), literal ``api_base`` values that
  are not safe https Azure hosts, missing route-specific endpoints or explicit
  non-``azure/`` credentials, unsupported Claude/Mistral endpoint shapes,
  parameter dropping or content-policy fallback,
  fallback targets that are not defined aliases, and
  production aliases (``--production``, repeatable) without a fallback.
- Compose file (top-level ``services``): pipe the JSON output of
  ``docker compose config --format json`` into ``-`` so resolved secrets are
  never stored. Findings: images without a ``sha256`` digest that use no tag,
  a floating tag, or an unresolved variable. Environment values are not
  inspected in this mode.

Findings print as ``<location>: <message>`` and never include values.
``--self-test`` runs built-in synthetic cases without any input file.
Exit codes: 0 clean, 1 findings, 2 unreadable input or bad arguments.
Limitations: static checks only; it does not contact the proxy, a registry or
a provider, and cannot prove that a referenced variable holds a secret.
"""

import argparse
from collections.abc import Iterator, Mapping, Sequence
import json
from pathlib import Path
import re
import sys
from typing import Final
from urllib.parse import SplitResult, urlsplit

EXIT_CLEAN: Final[int] = 0
EXIT_FINDINGS: Final[int] = 1
EXIT_INVALID: Final[int] = 2
ENV_REFERENCE: Final[str] = "os.environ/"
SENSITIVE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "api_key",
        "master_key",
        "salt_key",
        "database_url",
        "password",
        "redis_password",
        "azure_ad_token",
        "client_secret",
        "langfuse_public_key",
        "langfuse_secret_key",
    }
)
SENSITIVE_SUFFIXES: Final[tuple[str, ...]] = (
    "_api_key",
    "_secret",
    "_password",
    "_token",
)
FLOATING_TAGS: Final[frozenset[str]] = frozenset(
    {"latest", "main-latest", "main-stable", "stable", "main", "nightly", "dev", "edge"}
)
AZURE_ROUTE_PREFIXES: Final[tuple[str, ...]] = ("azure/", "azure_ai/", "openai/")
AZURE_HOST_SUFFIXES: Final[tuple[str, ...]] = (
    ".openai.azure.com",
    ".services.ai.azure.com",
    ".cognitiveservices.azure.com",
    ".inference.ai.azure.com",
)
_OPENAI_ROUTE = "openai/"
_AZURE_AI_ROUTE = "azure_ai/"
_ENV_NAME = re.compile(r"os\.environ/[A-Za-z_][A-Za-z0-9_]*\Z")
_KEY_LIKE = re.compile(r"^(sk-|sk_|pk-lf-|sk-lf-)[A-Za-z0-9_-]{8,}")
_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
_SHA256_HEX_CHARS = 64
_SELF_TEST_TIMEOUT = 10
_FALLBACK_KEYS = ("fallbacks", "context_window_fallbacks", "content_policy_fallbacks")


def _walk(value: object, location: str) -> Iterator[tuple[str, str, object]]:
    if isinstance(value, Mapping):
        for key, item in value.items():
            path = f"{location}.{key}" if location else str(key)
            yield path, str(key), item
            yield from _walk(item, path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            path = f"{location}[{index}]"
            yield path, "", item
            yield from _walk(item, path)


def _sensitive(key: str) -> bool:
    lowered = key.lower()
    return lowered in SENSITIVE_KEYS or lowered.endswith(SENSITIVE_SUFFIXES)


def secret_findings(document: Mapping[str, object]) -> list[str]:
    """Report literal credentials and key-like strings by location only."""
    findings: list[str] = []
    for path, key, value in _walk(document, ""):
        if key and _sensitive(key) and not _env_reference(value):
            findings.append(f"{path}: credential must be an {ENV_REFERENCE} reference")
        elif isinstance(value, str) and _KEY_LIKE.match(value):
            findings.append(f"{path}: value looks like a literal provider key")
    return findings


def _positive_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value > 0


def _section(document: Mapping[str, object], name: str) -> Mapping[str, object]:
    value = document.get(name)
    return value if isinstance(value, Mapping) else {}


def _deployments(
    document: Mapping[str, object],
) -> Iterator[tuple[str, str, Mapping[str, object]]]:
    entries = document.get("model_list")
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        location = f"model_list[{index}]"
        if not isinstance(entry, Mapping):
            continue
        alias = entry.get("model_name")
        params = entry.get("litellm_params")
        yield (
            location,
            alias if isinstance(alias, str) else "",
            params if isinstance(params, Mapping) else {},
        )


def _timeout_problem(timeout: object, *, has_global_timeout: bool) -> str | None:
    if timeout is not None and not _positive_number(timeout):
        return "timeout: must be positive"
    if timeout is None and not has_global_timeout:
        return "timeout: no timeout configured"
    return None


def _env_reference(value: object) -> bool:
    return isinstance(value, str) and _ENV_NAME.fullmatch(value) is not None


def _azure_base(value: str) -> SplitResult | None:
    if re.search(r"[\s\x00-\x20\x7f\\?#]", value):
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    invalid_authority = "@" in parts.netloc or port == 0 or parts.netloc.endswith(":")
    valid_host = parts.scheme == "https" and host.endswith(AZURE_HOST_SUFFIXES)
    if invalid_authority or not valid_host:
        return None
    if parts.path.split("/").count("v1") > 1:
        return None
    return parts


def _endpoint_matches(model: str, parts: SplitResult) -> bool:
    host = parts.hostname or ""
    path = parts.path.removesuffix("/")
    if "claude" in model:
        return host.endswith(".services.ai.azure.com") and path in {
            "/anthropic",
            "/anthropic/v1/messages",
        }
    if path.startswith("/anthropic"):
        return False
    if model.startswith(_AZURE_AI_ROUTE):
        # Foundry /openai/v1 support needs a separately reviewed newer proxy.
        return "/openai/v1" not in path and path.split("/").count("v1") <= 1
    if host.endswith(".inference.ai.azure.com"):
        return False
    return not model.startswith(_OPENAI_ROUTE) or path == "/openai/v1"


def _base_problem(model: str, value: object) -> str | None:
    if value is None:
        if model.startswith((_OPENAI_ROUTE, _AZURE_AI_ROUTE)):
            route = model.split("/", maxsplit=1)[0]
            return f"api_base: {route}/ routes need an Azure v1 endpoint or provider-specific endpoint"
        return None
    if _env_reference(value):
        return None
    parts = _azure_base(value) if isinstance(value, str) else None
    if parts is None:
        return (
            "api_base: must be an https Azure endpoint or a named environment reference"
        )
    if not _endpoint_matches(model, parts):
        return "api_base: endpoint path or host is unsupported for this route"
    return None


def _model_problem(params: Mapping[str, object]) -> str | None:
    model = params.get("model")
    if not isinstance(model, str) or not model:
        return "model: model is required"
    if not model.startswith(AZURE_ROUTE_PREFIXES):
        allowed = ", ".join(AZURE_ROUTE_PREFIXES)
        return f"model: route is not Azure; use one of {allowed}"
    if "claude" in model and not model.startswith("azure_ai/claude-"):
        return "model: Claude requires azure_ai/claude-<reviewed-deployment>"
    return _base_problem(model, params.get("api_base"))


def _auth_problem(params: Mapping[str, object]) -> str | None:
    model = params.get("model")
    if not isinstance(model, str) or model.startswith("azure/"):
        return None
    fields = (
        ("api_key", "azure_ad_token")
        if model.startswith(_AZURE_AI_ROUTE)
        else ("api_key",)
    )
    if not any(_env_reference(params.get(field)) for field in fields):
        return "auth: route needs an explicit credential reference; azure/ refresh does not apply"
    return None


def deployment_findings(document: Mapping[str, object]) -> list[str]:
    """Report missing aliases, missing timeouts and non-Azure model routes."""
    has_global_timeout = _positive_number(
        _section(document, "router_settings").get("timeout")
    ) or _positive_number(_section(document, "litellm_settings").get("request_timeout"))
    findings: list[str] = []
    for location, alias, params in _deployments(document):
        if not alias:
            findings.append(f"{location}.model_name: alias is required")
        problems = (
            _timeout_problem(
                params.get("timeout"), has_global_timeout=has_global_timeout
            ),
            _model_problem(params),
            _auth_problem(params),
        )
        findings.extend(
            f"{location}.litellm_params.{problem}" for problem in problems if problem
        )
    return findings


def _policy_findings(document: Mapping[str, object]) -> list[str]:
    findings: list[str] = []
    for path, key, value in _walk(document, ""):
        if key == "drop_params" and value is not False:
            findings.append(f"{path}: unsupported parameters must fail closed")
        if key == "content_policy_fallbacks" and value != []:
            findings.append(f"{path}: refusal fallback is not permitted")
    return findings


def _fallback_rules(
    document: Mapping[str, object],
) -> Iterator[tuple[str, str, str, list[object]]]:
    for section in ("router_settings", "litellm_settings"):
        settings = _section(document, section)
        for key in _FALLBACK_KEYS:
            rules = settings.get(key)
            for index, rule in enumerate(rules if isinstance(rules, list) else []):
                if not isinstance(rule, Mapping):
                    continue
                for source, targets in rule.items():
                    location = f"{section}.{key}[{index}].{source}"
                    yield (
                        location,
                        key,
                        str(source),
                        (targets if isinstance(targets, list) else []),
                    )


def _rule_findings(
    document: Mapping[str, object], aliases: set[str]
) -> tuple[list[str], set[str]]:
    findings: list[str] = []
    covered: set[str] = set()
    for location, key, source, targets in _fallback_rules(document):
        if not targets:
            findings.append(f"{location}: fallback list is empty")
        findings.extend(
            f"{location}: target is undefined or the source alias"
            for target in targets
            if target not in aliases or target == source
        )
        if key == "fallbacks" and targets:
            covered.add(source)
    return findings, covered


def fallback_findings(
    document: Mapping[str, object], *, production: Sequence[str]
) -> list[str]:
    """Report undefined fallback targets and production aliases without fallbacks.

    Args:
        document (Mapping[str, object]): Decoded LiteLLM configuration.
        production (Sequence[str]): Aliases that must have a general fallback.

    Returns:
        list[str]: Findings with locations only.
    """
    aliases = {alias for _, alias, _ in _deployments(document) if alias}
    findings, covered = _rule_findings(document, aliases)
    defaults = _section(document, "router_settings").get("default_fallbacks")
    has_default = isinstance(defaults, list) and bool(defaults)
    for alias in production:
        if alias not in aliases:
            findings.append(f"--production {alias}: alias is not defined")
        elif alias not in covered and not has_default:
            findings.append(f"--production {alias}: production alias has no fallback")
    return findings


def _image_problem(image: str) -> str | None:
    if "${" in image:
        return "unresolved variable; check resolved config"
    if _DIGEST.search(image):
        return None
    last = image.rsplit("/", 1)[-1]
    tag = last.split(":", 1)[1] if ":" in last else ""
    if not tag:
        return "image has no tag or digest"
    if tag in FLOATING_TAGS or tag.endswith("-latest"):
        return "floating tag; pin a release and digest"
    return "tag without digest; add @sha256 digest"


def image_findings(document: Mapping[str, object]) -> list[str]:
    """Report compose images that are not pinned by digest or a fixed tag."""
    findings: list[str] = []
    for name, service in sorted(_section(document, "services").items()):
        image = service.get("image") if isinstance(service, Mapping) else None
        problem = _image_problem(image) if isinstance(image, str) and image else None
        if problem:
            findings.append(f"services.{name}.image: {problem}")
    return findings


def check(document: Mapping[str, object], *, production: Sequence[str]) -> list[str]:
    """Dispatch on document kind and return sorted findings.

    Args:
        document (Mapping[str, object]): Decoded JSON document.
        production (Sequence[str]): Production aliases for LiteLLM configs.

    Returns:
        list[str]: Sorted findings.

    Raises:
        ValueError: The document is neither a LiteLLM config nor a compose file.
    """
    if "model_list" in document:
        findings = [
            *secret_findings(document),
            *deployment_findings(document),
            *fallback_findings(document, production=production),
            *_policy_findings(document),
        ]
    elif "services" in document:
        findings = image_findings(document)
    else:
        message = "expected a LiteLLM config (model_list) or compose file (services)"
        raise ValueError(message)
    return sorted(findings)


def _load(source: str) -> Mapping[str, object]:
    text = sys.stdin.read() if source == "-" else Path(source).read_text("utf-8")
    document: object = json.loads(text)
    if not isinstance(document, dict):
        message = "expected a JSON object"
        raise TypeError(message)
    return {str(key): value for key, value in document.items()}


def _self_test_cases() -> list[tuple[str, Mapping[str, object], str | None]]:
    # pragma: allowlist nextline secret: synthetic rejection fixture
    secret = "sk-" + "synthetic-selftest-value"
    env_key = ENV_REFERENCE + "AZURE_API_KEY"

    def config(**params: object) -> dict[str, object]:
        deployment = {"model": "azure/deployment", "api_key": env_key, **params}
        return {"model_list": [{"model_name": "chat", "litellm_params": deployment}]}

    covered = {
        **config(timeout=_SELF_TEST_TIMEOUT),
        "router_settings": {"default_fallbacks": ["chat"]},
    }
    pinned = "registry.example/gateway:1.0.0@sha256:" + "0" * _SHA256_HEX_CHARS
    return [
        ("clean config", covered, None),
        (
            "literal key",
            config(api_key=secret, timeout=_SELF_TEST_TIMEOUT),
            "credential must be",
        ),
        ("missing timeout", config(), "no timeout configured"),
        (
            "non-Azure route",
            config(model="example/model", timeout=_SELF_TEST_TIMEOUT),
            "route is not Azure",
        ),
        (
            "openai route without Azure base",
            config(model="openai/deployment", timeout=_SELF_TEST_TIMEOUT),
            "need an Azure v1 endpoint",
        ),
        (
            "openai route on a foreign host",
            config(
                model="openai/deployment",
                api_base="https://models.example/v1",
                timeout=_SELF_TEST_TIMEOUT,
            ),
            "must be an https Azure endpoint",
        ),
        (
            "azure route on a foreign host",
            config(
                model="azure/deployment",
                api_base="https://api.example.com",
                timeout=_SELF_TEST_TIMEOUT,
            ),
            "must be an https Azure endpoint",
        ),
        (
            "azure route over plain http",
            config(
                model="azure/deployment",
                api_base="http://res.openai.azure.com",
                timeout=_SELF_TEST_TIMEOUT,
            ),
            "must be an https Azure endpoint",
        ),
        ("no fallback", config(timeout=_SELF_TEST_TIMEOUT), "has no fallback"),
        ("pinned image", {"services": {"s": {"image": pinned}}}, None),
        ("floating image", {"services": {"s": {"image": "x/y:latest"}}}, "floating"),
    ]


def self_test() -> list[str]:
    """Run built-in synthetic cases and return unmet expectations."""
    failures: list[str] = []
    for label, document, expected in _self_test_cases():
        findings = check(
            document, production=["chat"] if "model_list" in document else []
        )
        if expected is None and findings:
            failures.append(f"{label}: expected no findings")
        elif expected is not None and not any(expected in item for item in findings):
            failures.append(f"{label}: expected a finding containing {expected!r}")
    return failures


def _run_self_test() -> int:
    failures = self_test()
    for failure in failures:
        sys.stderr.write(failure + "\n")
    if failures:
        return EXIT_FINDINGS
    sys.stdout.write("check_gateway_config self-test passed.\n")
    return EXIT_CLEAN


def main(argv: Sequence[str] | None = None) -> int:
    """Run the checker.

    Returns 0 clean, 1 findings, 2 invalid input or arguments.
    """
    parser = argparse.ArgumentParser(description="Check model gateway configuration.")
    parser.add_argument(
        "source", nargs="?", help="JSON file path, or - for standard input"
    )
    parser.add_argument("--production", action="append", default=[])
    parser.add_argument(
        "--self-test", action="store_true", help="run built-in checks and exit"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return EXIT_CLEAN if error.code == EXIT_CLEAN else EXIT_INVALID
    if args.self_test:
        return _run_self_test()
    if args.source is None:
        sys.stderr.write("invalid input: a source path or - is required\n")
        return EXIT_INVALID
    try:
        findings = check(_load(args.source), production=args.production)
    except (OSError, TypeError, ValueError) as error:
        sys.stderr.write(f"invalid input: {error}\n")
        return EXIT_INVALID
    for finding in findings:
        sys.stdout.write(finding + "\n")
    return EXIT_FINDINGS if findings else EXIT_CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
