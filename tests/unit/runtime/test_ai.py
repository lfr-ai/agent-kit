import asyncio
from dataclasses import FrozenInstanceError, replace
from typing import Final

import pytest

from platform_kit_runtime.ai import (
    AIConfigurationError,
    AIFinishReason,
    AIMessage,
    AIRole,
    AIUsage,
    TextGenerationConfig,
    TextRequest,
    TextResult,
)
from platform_kit_runtime.application.ai import TextGenerationService

ENDPOINT: Final[str] = "https://provider.invalid/openai/v1/"
RESOURCE: Final[str] = "https://resource.openai.azure.com"


@pytest.mark.parametrize(
    "overrides",
    [
        {"api_key": "secret"},
        {"api_key": ""},
        {"entra_authentication": "true"},
        {"entra_authentication": False},
        {"model": "azure/deployment"},
        {"model": "openai/"},
        {"api_base": "https://provider.invalid"},
        {"api_base": "http://localhost/openai/v1/"},
        {"api_version": "2024-10-21"},
    ],
)
def test_entra_requires_keyless_explicit_openai_v1(
    overrides: dict[str, object],
) -> None:
    config = TextGenerationConfig(
        model="openai/deployment",
        api_base="https://provider.invalid/openai/v1/",
        entra_authentication=True,
    )
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        replace(config, **overrides)


def test_omitted_key_never_enables_ambient_authentication() -> None:
    with pytest.raises(AIConfigurationError):
        TextGenerationConfig(model="openai/deployment", api_base=ENDPOINT)


@pytest.mark.parametrize("api_version", ["preview", "latest"])
@pytest.mark.parametrize("entra", [False, True])
def test_v1_api_versions_are_accepted(api_version: str, *, entra: bool) -> None:
    config = TextGenerationConfig(
        model="openai/deployment",
        api_key=None if entra else "synthetic-secret",
        api_base=ENDPOINT,
        api_version=api_version,
        entra_authentication=entra,
    )

    assert config.api_version == api_version


@pytest.mark.parametrize(
    "api_version", ["2024-10-21", "2025-04-01-preview", "Preview", "v1", " latest"]
)
def test_dated_or_unknown_api_versions_are_rejected(api_version: str) -> None:
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        TextGenerationConfig(
            model="azure/deployment",
            api_key="synthetic-secret",
            api_base=RESOURCE,
            api_version=api_version,
        )


@pytest.mark.parametrize(
    "api_base",
    [
        "https://api.openai.com/v1",
        "https://api.openai.com/v1/",
        "https://provider.invalid",
        "https://provider.invalid/openai/v1",
        "https://provider.invalid/openai/deployments/chat",
        "https://private.invalid/v1",
    ],
)
def test_openai_route_requires_the_azure_v1_path(api_base: str) -> None:
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        TextGenerationConfig(
            model="openai/gpt-4o", api_key="synthetic-secret", api_base=api_base
        )


@pytest.mark.parametrize("model", ["azure/chat", "azure_ai/phi-4"])
@pytest.mark.parametrize(
    "api_base",
    [
        "https://apim.contoso.com/team-a/aoai",
        "https://resource.openai.azure.com/openai/v1/",
        "https://resource.services.ai.azure.com/models",
    ],
)
def test_resource_routes_reject_a_path_instead_of_dropping_it(
    model: str, api_base: str
) -> None:
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        TextGenerationConfig(model=model, api_key="synthetic-secret", api_base=api_base)


@pytest.mark.parametrize(
    "model",
    [
        "bedrock/anthropic.claude-v2",
        "vertex_ai/gemini-pro",
        "gemini/gemini-pro",
        "sagemaker/endpoint",
        "anthropic/claude",
        "ollama/llama3",
        "gpt-4o",
    ],
)
def test_non_azure_model_routes_are_rejected_without_echoing_values(
    model: str,
) -> None:
    with pytest.raises(AIConfigurationError) as caught:
        TextGenerationConfig(model=model, api_key="synthetic-secret", api_base=ENDPOINT)

    assert str(caught.value) == "AI configuration is invalid."
    assert "synthetic-secret" not in repr(caught.value)
    assert model not in repr(caught.value)


@pytest.mark.parametrize(
    ("model", "api_base"),
    [
        ("azure/chat", RESOURCE),
        ("azure_ai/phi-4", "https://resource.services.ai.azure.com/"),
        ("openai/chat", ENDPOINT),
        pytest.param("gateway/review-job", "https://proxy.invalid/v1", id="gateway"),
        pytest.param(
            "gateway/review-job",
            "https://proxy.invalid/team-a/v1/",
            id="gateway-prefixed-path",
        ),
        pytest.param(
            "gateway/review-job", "http://localhost:4000/v1", id="gateway-localhost"
        ),
        pytest.param(
            "gateway/review-job", "http://127.0.0.1:4000/v1/", id="gateway-ipv4"
        ),
        pytest.param("gateway/review-job", "http://[::1]:4000/v1", id="gateway-ipv6"),
    ],
)
def test_explicit_model_routes_are_accepted_with_a_key(
    model: str, api_base: str
) -> None:
    config = TextGenerationConfig(
        model=model, api_key="synthetic-secret", api_base=api_base
    )

    assert config.model == model
    assert config.api_base == api_base
    assert config.api_key == "synthetic-secret"
    assert config.api_version is None
    assert config.entra_authentication is False
    assert "synthetic-secret" not in repr(config)
    assert model not in repr(config)
    assert api_base not in repr(config)


@pytest.mark.parametrize(
    "overrides",
    [
        {"model": ""},
        {"model": "secret\nmodel"},
        {"api_key": ""},
        {"api_base": "https://user:secret@private.invalid"},
        {"api_base": None},
        {"api_base": ""},
        {"api_base": "https://private.invalid?key=secret"},
        {"api_base": "https://private.invalid/#secret"},
        {"api_base": "http://private.invalid"},
        {"api_base": "file:///secret"},
        {"api_base": "https://private.invalid:bad"},
        {"api_version": ""},
        {"timeout_seconds": 0},
        {"timeout_seconds": float("nan")},
        {"timeout_seconds": float("inf")},
        {"timeout_seconds": True},
        {"timeout_seconds": 301},
        {"timeout_seconds": 10**1000},
        {"num_retries": -1},
        {"num_retries": True},
        {"num_retries": 4},
    ],
)
def test_invalid_configuration_is_safe(overrides: dict[str, object]) -> None:
    config = TextGenerationConfig(
        model="openai/test", api_key="secret", api_base=ENDPOINT
    )
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        replace(config, **overrides)


@pytest.mark.parametrize(
    "fields",
    [
        {"messages": ()},
        {"messages": []},
        {"messages": ("secret",)},
        {
            "messages": (AIMessage(role=AIRole.USER, content="hello"),),
            "max_output_tokens": 0,
        },
        {
            "messages": (AIMessage(role=AIRole.USER, content="hello"),),
            "max_output_tokens": True,
        },
    ],
)
def test_invalid_request_fails_before_dispatch(fields: dict[str, object]) -> None:
    request = TextRequest(messages=(AIMessage(role=AIRole.USER, content="hello"),))
    with pytest.raises(AIConfigurationError):
        replace(request, **fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"messages": None},
        {"max_output_tokens": "5"},
        {"max_output_tokens": 1.0},
        {"messages": None, "max_output_tokens": "5"},
    ],
)
def test_untyped_request_fields_fail_closed(fields: dict[str, object]) -> None:
    request = TextRequest(messages=(AIMessage(role=AIRole.USER, content="hello"),))
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        replace(request, **fields)


@pytest.mark.parametrize(
    "overrides",
    [
        {"timeout_seconds": "30"},
        {"timeout_seconds": None},
        {"num_retries": "1"},
        {"num_retries": 1.0},
        {"timeout_seconds": "30", "num_retries": None},
    ],
)
def test_untyped_limits_fail_closed(overrides: dict[str, object]) -> None:
    config = TextGenerationConfig(
        model="openai/test", api_key="secret", api_base=ENDPOINT
    )
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        replace(config, **overrides)


@pytest.mark.parametrize(("timeout", "retries"), [(300, 3), (0.001, 0), (300.0, 1)])
def test_limit_bounds_are_inclusive(timeout: float, retries: int) -> None:
    config = TextGenerationConfig(
        model="openai/test",
        api_key="secret",
        api_base=ENDPOINT,
        timeout_seconds=timeout,
        num_retries=retries,
    )
    assert (config.timeout_seconds, config.num_retries) == (timeout, retries)


def test_records_are_immutable_and_reprs_exclude_sensitive_values() -> None:
    config = TextGenerationConfig(
        model="azure/private-deployment",
        api_key="secret-key",
        api_base="https://private.invalid",
        api_version="preview",
    )
    message = AIMessage(role=AIRole.USER, content="private-prompt")
    request = TextRequest(messages=(message,))
    assert "private" not in repr(config)
    assert "secret" not in repr(config)
    assert "private" not in repr(request)
    with pytest.raises(FrozenInstanceError):
        setattr(message, "content", "changed")  # noqa: B010 - frozen-record test


def test_message_rejects_non_text_and_untyped_role() -> None:
    message = AIMessage(role=AIRole.USER, content="private-prompt")
    with pytest.raises(AIConfigurationError):
        replace(message, role="user")
    with pytest.raises(AIConfigurationError):
        replace(message, content=None)


def test_service_accepts_a_port_without_optional_sdk() -> None:
    result = TextResult(
        text="answer",
        finish_reason=AIFinishReason.STOP,
        usage=AIUsage(input_tokens=1, output_tokens=2, total_tokens=3),
    )

    class FakeGenerator:
        async def generate(self, *, request: TextRequest) -> TextResult:
            assert request.messages
            return result

    service = TextGenerationService(generator=FakeGenerator())
    assert (
        asyncio.run(
            service.generate(
                request=TextRequest(
                    messages=(AIMessage(role=AIRole.USER, content="hello"),)
                )
            )
        )
        is result
    )


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://localhost:8080/v1",
        "http://127.0.0.1:8080/v1",
        "http://[::1]:8080/v1",
        "https://private.invalid/openai/v1/",
    ],
)
def test_local_and_on_premises_endpoints_are_explicit(endpoint: str) -> None:
    assert (
        TextGenerationConfig(
            model="openai/test", api_key="synthetic", api_base=endpoint
        ).api_base
        == endpoint
    )


@pytest.mark.parametrize(
    "endpoint",
    [
        "https:///v1",
        "https://user@private.invalid",
        "https://:synthetic@private.invalid",
        "https://private.invalid:0",
        "http://localhost:0/v1",
        "https://private.invalid/\x00",
        "https://private.invalid/a b",
        " https://private.invalid",
    ],
)
def test_endpoint_rejects_each_unsafe_part(endpoint: str) -> None:
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        TextGenerationConfig(
            model="openai/test", api_key="synthetic", api_base=endpoint
        )


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://private.invalid?",
        "https://private.invalid#",
        "https://private.invalid/v1?",
        "http://localhost:8080/v1#",
        "https://private.invalid/?#",
    ],
)
def test_endpoint_rejects_empty_query_or_fragment(endpoint: str) -> None:
    with pytest.raises(AIConfigurationError, match="AI configuration is invalid"):
        TextGenerationConfig(
            model="openai/test", api_key="synthetic", api_base=endpoint
        )
