"""Shared predicates for explicit settings and URLs; standard library only."""

from enum import StrEnum, auto, unique
from ipaddress import ip_address
from math import isfinite
from typing import Final
from urllib.parse import urlsplit

LOCALHOST: Final[str] = "localhost"
_QUERY_DELIMITER = "?"
_FRAGMENT_DELIMITER = "#"
_SELECTOR_SEPARATOR = "/"
_OPENAI_PROVIDER_PREFIX = "openai/"
_GATEWAY_PROVIDER_PREFIX = "gateway/"
_GATEWAY_V1_SUFFIXES = ("/v1", "/v1/")
OPENAI_V1_PATH: Final[str] = "/openai/v1/"
_ROOT_PATHS = frozenset({"", "/"})
# The v1 GA API takes no dated versions; ``preview`` opts into preview features.
_V1_API_VERSIONS = frozenset({"latest", "preview"})


@unique
class URLScheme(StrEnum):
    """URL schemes that runtime settings accept."""

    HTTP = auto()
    HTTPS = auto()
    REDIS = auto()
    REDISS = auto()


@unique
class AzureModelRoute(StrEnum):
    """Direct Azure deployment selector prefixes, also used for embeddings.

    Every route calls the Azure OpenAI v1 API (``/openai/v1/``) through the
    OpenAI SDK, which also serves compatible Foundry models sold by Azure. ``azure``
    (Azure OpenAI) and ``azure_ai`` (Foundry) are kept for configuration
    compatibility and take a resource endpoint without a path, to which
    ``/openai/v1/`` is appended. ``openai`` takes the full base URL ending in
    ``/openai/v1/``, or any path on a loopback development server.
    """

    AZURE = auto()
    AZURE_AI = auto()
    OPENAI = auto()


def is_nonblank(value: object) -> bool:
    """Return whether ``value`` is printable text with a non-whitespace character."""
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def is_azure_model_selector(value: object) -> bool:
    """Return whether ``value`` is ``<route>/<deployment>`` for a supported route."""
    if not is_nonblank(value) or not isinstance(value, str):
        return False
    route, separator, deployment = value.partition(_SELECTOR_SEPARATOR)
    named_deployment = bool(separator) and bool(deployment.strip())
    return named_deployment and route in AzureModelRoute


def is_gateway_model_selector(value: object) -> bool:
    """Return whether ``value`` names a printable, nonblank gateway job alias.

    Aliases are operator-owned identifiers, not a registry of model vendors.
    """
    if not isinstance(value, str) or not is_nonblank(value):
        return False
    return value.startswith(_GATEWAY_PROVIDER_PREFIX) and bool(
        value.removeprefix(_GATEWAY_PROVIDER_PREFIX).strip()
    )


def is_gateway_v1_base(value: object) -> bool:
    """Return whether ``value`` is a plain HTTPS v1 base, or loopback HTTP.

    Paths may have a prefix but must end in ``/v1`` or ``/v1/``. The caller
    passes the validated URL unchanged; this predicate establishes neither
    upstream protocol support nor Azure residency.
    """
    if not is_service_endpoint(value, allow_loopback_http=True):
        return False
    return isinstance(value, str) and urlsplit(value).path.endswith(
        _GATEWAY_V1_SUFFIXES
    )


def split_model_selector(model: str) -> tuple[str, str]:
    """Return ``(route, name)``, preserving the deployment or job alias suffix."""
    route, _, deployment = model.partition(_SELECTOR_SEPARATOR)
    return route, deployment


def is_v1_api_version(value: object) -> bool:
    """Return whether ``value`` is an ``api-version`` the Azure v1 API accepts."""
    return value in _V1_API_VERSIONS


def is_azure_v1_base(
    *, model: str, api_base: object, allow_loopback_http: bool = False
) -> bool:
    """Return whether ``api_base`` reaches the Azure v1 API for a valid selector.

    ``azure``/``azure_ai`` require a resource endpoint without a path, so no
    gateway prefix is silently dropped. ``openai`` requires the path to be
    exactly ``/openai/v1/``, except on a loopback development server, so public
    non-Azure OpenAI-compatible endpoints are rejected. The host itself is not
    restricted: custom domains and private endpoints are valid Azure origins.

    Args:
        model (str): Validated ``<route>/<deployment>`` selector.
        api_base (object): Candidate endpoint.
        allow_loopback_http (bool): Also accept ``http`` on a loopback host.

    Returns:
        bool: True when the endpoint has the shape required by the route.
    """
    if not is_service_endpoint(api_base, allow_loopback_http=allow_loopback_http):
        return False
    if not isinstance(api_base, str):
        return False
    parsed = urlsplit(api_base)
    route, _ = split_model_selector(model)
    if route != AzureModelRoute.OPENAI:
        return parsed.path in _ROOT_PATHS
    return parsed.path == OPENAI_V1_PATH or is_loopback_host(parsed.hostname)


def is_int_in_range(value: object, *, low: int, high: int) -> bool:
    """Return whether ``value`` is an exact ``int`` within ``[low, high]``.

    Booleans and other ``int`` subclasses are rejected.

    Args:
        value (object): Candidate setting.
        low (int): Inclusive lower bound.
        high (int): Inclusive upper bound.

    Returns:
        bool: True when ``value`` is a plain integer in range.
    """
    return type(value) is int and low <= value <= high


def is_bounded_seconds(value: object, *, maximum: float) -> bool:
    """Return whether ``value`` is a finite positive non-boolean duration.

    Args:
        value (object): Candidate duration in seconds.
        maximum (float): Inclusive upper bound.

    Returns:
        bool: True when ``0 < value <= maximum``.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    # The range check runs first because isfinite cannot take huge integers.
    return 0 < value <= maximum and isfinite(value)


def is_loopback_host(host: str | None) -> bool:
    """Return whether ``host`` is ``localhost`` or a literal loopback IP address."""
    if host is None:
        return False
    if host == LOCALHOST:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def has_query_or_fragment(url: str) -> bool:
    """Return whether ``url`` has a query or fragment delimiter, even an empty one.

    ``urlsplit`` drops an empty ``?`` or ``#``, so the raw text is checked.
    """
    return _QUERY_DELIMITER in url or _FRAGMENT_DELIMITER in url


def is_service_endpoint(value: object, *, allow_loopback_http: bool = False) -> bool:
    """Return whether ``value`` is a plain HTTPS service URL.

    A plain URL has a host, no port ``0``, no user information, no query or
    fragment, and only printable characters without whitespace. A path is
    allowed.

    Args:
        value (object): Candidate endpoint.
        allow_loopback_http (bool): Also accept ``http`` on ``localhost`` or a
            literal loopback IP address, for local development.

    Returns:
        bool: True when the endpoint is safe to pass to an SDK.
    """
    if not is_nonblank(value) or not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    host = parsed.hostname
    plain = (
        bool(host)
        and port != 0
        and parsed.username is None
        and parsed.password is None
        and not has_query_or_fragment(value)
        and not any(character.isspace() for character in value)
    )
    if not plain:
        return False
    if parsed.scheme == URLScheme.HTTPS:
        return True
    return (
        allow_loopback_http
        and parsed.scheme == URLScheme.HTTP
        and is_loopback_host(host)
    )


def is_openai_v1_deployment(*, model: object, api_base: object) -> bool:
    """Return whether settings name a deployment on an HTTPS ``/openai/v1/`` base.

    Keyless Microsoft Entra calls require this explicit shape: the SDK sends
    the token as a bearer header and no API version, which the Azure OpenAI
    v1 API accepts.

    Args:
        model (object): Deployment selector; must be ``openai/<deployment>`` with a
            non-blank deployment name.
        api_base (object): Endpoint; must be a plain HTTPS service URL whose
            path is exactly ``/openai/v1/``. Loopback HTTP is rejected.

    Returns:
        bool: True when both values have the required shape.
    """
    if not isinstance(model, str) or not model.startswith(_OPENAI_PROVIDER_PREFIX):
        return False
    deployment = model.removeprefix(_OPENAI_PROVIDER_PREFIX)
    if not deployment.strip() or not is_service_endpoint(api_base):
        return False
    return isinstance(api_base, str) and urlsplit(api_base).path == OPENAI_V1_PATH
