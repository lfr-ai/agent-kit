"""Run the shipped managed-prompt examples in memory, without an SDK or network."""

import ast
from collections.abc import Mapping
from pathlib import Path
import runpy
import sys
from types import FunctionType, ModuleType

import pytest

_ASSETS = (
    Path(__file__).resolve().parents[3]
    / "packages"
    / "ai"
    / ".apm"
    / "skills"
    / "kit-llm-client"
    / "assets"
)
_CASES = (
    "test_version_selection_and_metadata",
    "test_label_can_resolve_to_a_different_version",
    "test_invalid_selection_is_rejected",
    "test_missing_and_extra_variables_are_private",
    "test_fetch_failure_is_private_and_fail_closed",
    "test_zero_cache_ttl_is_forwarded",
    "test_cache_ttl_must_be_explicit",
    "test_cache_ttl_requires_a_nonnegative_actual_integer",
    "test_resolved_version_requires_a_positive_actual_integer",
    "test_unapproved_prompt_shapes_are_rejected",
    "test_mismatched_identity_is_rejected",
    "test_invalid_adapter_configuration_is_rejected",
)


@pytest.fixture
def managed_prompt_cases(
    monkeypatch: pytest.MonkeyPatch,
) -> Mapping[str, object]:
    for name in ("chat", "chat.application", "chat.infrastructure"):
        package = ModuleType(name)
        vars(package)["__path__"] = []
        monkeypatch.setitem(sys.modules, name, package)
    for name, filename in (
        ("chat.core", "core.py.template"),
        ("chat.application.managed_prompts", "managed_prompts.py.template"),
        ("chat.infrastructure.langfuse_prompts", "langfuse_prompts.py.template"),
    ):
        module = ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        vars(module).update(runpy.run_path(str(_ASSETS / filename), run_name=name))
    return runpy.run_path(str(_ASSETS / "test_managed_prompts.py.template"))


@pytest.mark.parametrize("case", _CASES)
def test_copied_managed_prompt_behavior(
    case: str, managed_prompt_cases: Mapping[str, object]
) -> None:
    example = managed_prompt_cases[case]
    assert isinstance(example, FunctionType)
    example()


def _imported_modules(tree: ast.Module) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            if node.module is not None:
                modules.append(node.module)
        elif isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
    return modules


@pytest.mark.parametrize(
    "filename",
    [
        "core.py.template",
        "policies.py.template",
        "managed_prompts.py.template",
        "redaction.py.template",
    ],
)
def test_chat_contract_and_application_import_inward(filename: str) -> None:
    tree = ast.parse((_ASSETS / filename).read_text(encoding="utf-8"))
    modules = _imported_modules(tree)
    assert all(
        module.partition(".")[0] in sys.stdlib_module_names or module == "chat.core"
        for module in modules
    ), f"{filename}: imports outside Core/Application: {modules}"
    if filename == "core.py.template":
        assert all(not module.startswith("chat.") for module in modules), filename


@pytest.mark.parametrize("filename", ["core.py.template", "policies.py.template"])
@pytest.mark.parametrize(
    "sdk", ["openai", "litellm", "anthropic", "mistralai", "arbitrary_provider"]
)
@pytest.mark.parametrize(
    "source",
    [
        "import {sdk} as provider\n",
        "from {sdk}.types import Client\n",
        "def connect():\n    import {sdk}.types as provider\n",
        "if TYPE_CHECKING:\n    from {sdk} import Client\n",
    ],
    ids=("import", "from-submodule", "nested-import", "type-checking-from"),
)
def test_chat_inward_guard_rejects_provider_sdk_imports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    filename: str,
    sdk: str,
    source: str,
) -> None:
    (tmp_path / filename).write_text(source.format(sdk=sdk), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_ASSETS", tmp_path)

    with pytest.raises(AssertionError, match=sdk):
        test_chat_contract_and_application_import_inward(filename)
