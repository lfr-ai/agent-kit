"""Offline stand-in for the ``openai`` module surface used by the runtime adapters."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from types import ModuleType, SimpleNamespace

type Create = Callable[..., Awaitable[object]]


class FakeAPIError(Exception):
    pass


class FakeAPIStatusError(FakeAPIError):
    def __init__(self, message: str = "", *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class FakeAuthenticationError(FakeAPIStatusError):
    pass


class FakePermissionDeniedError(FakeAPIStatusError):
    pass


class FakeBadRequestError(FakeAPIStatusError):
    pass


class FakeNotFoundError(FakeAPIStatusError):
    pass


class FakeUnprocessableEntityError(FakeAPIStatusError):
    pass


class FakeRateLimitError(FakeAPIStatusError):
    pass


class FakeInternalServerError(FakeAPIStatusError):
    pass


class FakeAPIConnectionError(FakeAPIError):
    pass


class FakeAPITimeoutError(FakeAPIConnectionError):
    pass


class FakeResponse:
    def __init__(self, *, payload: object) -> None:
        self.payload = payload

    def model_dump(self, *, warnings: bool = True) -> object:
        del warnings
        return self.payload


async def _unexpected(**kwargs: object) -> object:
    del kwargs
    raise AssertionError


@dataclass(slots=True, kw_only=True)
class FakeOpenAI:
    """Records client options and calls; routes ``create`` to replaceable fakes.

    Like the released SDK, a callable ``api_key`` is awaited before each call.
    """

    chat: Create = _unexpected
    embeddings: Create = _unexpected
    clients: list[dict[str, object]] = field(default_factory=list)
    calls: list[dict[str, object]] = field(default_factory=list)
    bearers: list[str] = field(default_factory=list)
    module: ModuleType = field(init=False)

    def __post_init__(self) -> None:
        module = ModuleType("openai")
        errors: dict[str, type[Exception]] = {
            "APIStatusError": FakeAPIStatusError,
            "APIResponseValidationError": FakeAPIError,
            "AuthenticationError": FakeAuthenticationError,
            "PermissionDeniedError": FakePermissionDeniedError,
            "BadRequestError": FakeBadRequestError,
            "NotFoundError": FakeNotFoundError,
            "UnprocessableEntityError": FakeUnprocessableEntityError,
            "RateLimitError": FakeRateLimitError,
            "InternalServerError": FakeInternalServerError,
            "APIConnectionError": FakeAPIConnectionError,
            "APITimeoutError": FakeAPITimeoutError,
        }
        for name, error in errors.items():
            setattr(module, name, error)
        vars(module)["AsyncOpenAI"] = self._client
        self.module = module

    async def _authorize(self, api_key: object) -> None:
        bearer = api_key
        if callable(api_key):
            pending = api_key()
            assert isinstance(pending, Awaitable)
            bearer = await pending
        assert isinstance(bearer, str)
        self.bearers.append(bearer)

    def _client(self, **options: object) -> SimpleNamespace:
        self.clients.append(options)
        api_key = options["api_key"]

        async def chat(**kwargs: object) -> object:
            await self._authorize(api_key)
            self.calls.append(kwargs)
            return await self.chat(**kwargs)

        async def embeddings(**kwargs: object) -> object:
            await self._authorize(api_key)
            self.calls.append(kwargs)
            return await self.embeddings(**kwargs)

        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=chat)),
            embeddings=SimpleNamespace(create=embeddings),
        )
