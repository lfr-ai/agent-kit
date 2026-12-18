"""Immutable routing and read-only manager contracts; no provider dependencies."""

from dataclasses import dataclass, field
from enum import StrEnum, auto, unique
from typing import Final, Protocol, TypeGuard
from urllib.parse import urlsplit

from platform_kit_runtime.core.ai import AIConfigurationError, AIProtocolError, AIUsage
from platform_kit_runtime.core.validation import is_nonblank, is_service_endpoint

MAX_PROMPT_CHARS: Final[int] = 16_000
MAX_TOOL_CALLS: Final[int] = 2
TOOL_NAMES: Final[frozenset[str]] = frozenset({"word_count", "summarize", "review"})
_MAX_CALL_ID_CHARS = 256


@unique
class AgentRoute(StrEnum):
    """Closed set of execution paths, not permissions."""

    DIRECT = auto()
    AGENT = auto()
    FLEET = auto()
    REVIEW = auto()


def is_probability(value: object) -> TypeGuard[int | float]:
    """Accept finite numbers in the unit interval, excluding booleans."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return 0 <= value <= 1


def validate_threshold(threshold: float) -> None:
    """Reject invalid or disabled abstention with ``AIConfigurationError``."""
    if not is_probability(threshold) or threshold == 0:
        raise AIConfigurationError


def is_agent_text(value: object) -> bool:
    """Allow multiline text but not empty values or embedded null characters."""
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionConfig:
    """Operator-selected Foundry resource origin, deployment and routing threshold."""

    endpoint: str = field(repr=False)
    deployment: str = field(repr=False)
    threshold: float

    def __post_init__(self) -> None:
        """Require an HTTPS origin and deployment before acquiring credentials."""
        if not is_service_endpoint(self.endpoint) or "\\" in self.endpoint:
            raise AIConfigurationError
        if urlsplit(self.endpoint).path not in {"", "/"}:
            raise AIConfigurationError
        if (
            not is_nonblank(self.deployment)
            or self.deployment != self.deployment.strip()
        ):
            raise AIConfigurationError
        validate_threshold(self.threshold)


def _validate_usage(usage: AIUsage) -> None:
    if not isinstance(usage, AIUsage):
        raise AIProtocolError
    counts = (usage.input_tokens, usage.output_tokens, usage.total_tokens)
    if any(type(count) is not int or count < 0 for count in counts):
        raise AIProtocolError
    if usage.input_tokens + usage.output_tokens != usage.total_tokens:
        raise AIProtocolError


@dataclass(frozen=True, slots=True, kw_only=True)
class RoutingDecision:
    """The selected route and its own probability, not a separate confidence score."""

    route: AgentRoute
    probability: float
    usage: AIUsage

    def __post_init__(self) -> None:
        """Reject malformed selections before dispatch."""
        if not isinstance(self.route, AgentRoute) or not is_probability(
            self.probability
        ):
            raise AIProtocolError
        _validate_usage(self.usage)


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolCall:
    """A proposed operation on the original input; there are no model arguments."""

    call_id: str = field(repr=False)
    name: str = field(repr=False)

    def __post_init__(self) -> None:
        """Reject invalid call identities before they can enter the history."""
        if not is_nonblank(self.call_id) or len(self.call_id) > _MAX_CALL_ID_CHARS:
            raise AIProtocolError
        if not is_nonblank(self.name):
            raise AIProtocolError


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolResult:
    """A read-only observation correlated with exactly one manager request."""

    call: ToolCall
    content: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentTurn:
    """A single manager action or a final answer, never both."""

    usage: AIUsage
    call: ToolCall | None = None
    text: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        """Reject empty, ambiguous or malformed manager output."""
        _validate_usage(self.usage)
        if self.call is None:
            if not is_agent_text(self.text):
                raise AIProtocolError
        elif not isinstance(self.call, ToolCall) or self.text is not None:
            raise AIProtocolError


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentResult:
    """Effective route, optional answer, ordered tool names and aggregate usage."""

    route: AgentRoute
    text: str | None = field(repr=False)
    tools: tuple[str, ...]
    usage: AIUsage

    def __post_init__(self) -> None:
        """Reject invalid answers before they can become durable progress."""
        _validate_usage(self.usage)
        if not isinstance(self.route, AgentRoute) or not isinstance(self.tools, tuple):
            raise AIProtocolError
        if (self.route is AgentRoute.REVIEW) != (self.text is None):
            raise AIProtocolError
        if self.text is not None and not is_agent_text(self.text):
            raise AIProtocolError
        self._validate_tools()

    def _validate_tools(self) -> None:
        if self.tools and self.route is not AgentRoute.AGENT:
            raise AIProtocolError
        if len(self.tools) > MAX_TOOL_CALLS or not all(map(is_nonblank, self.tools)):
            raise AIProtocolError
        if len(set(self.tools)) != len(self.tools) or not TOOL_NAMES.issuperset(
            self.tools
        ):
            raise AIProtocolError


class DecisionRouter(Protocol):
    """Classify one request without taking action."""

    async def decide(self, *, prompt: str) -> RoutingDecision:
        """Return the selected route, probability and usage."""
        ...


class AgentChat(Protocol):
    """Manager using bounded, application-owned tool definitions."""

    async def turn(self, *, prompt: str, results: tuple[ToolResult, ...]) -> AgentTurn:
        """Request one tool or finish using the ordered observations."""
        ...


class AgentRunner(Protocol):
    """Application port for a previously authorized request."""

    async def run(self, *, prompt: str) -> AgentResult:
        """Run one bounded task, including routing."""
        ...
