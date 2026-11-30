"""The standard SPA shell assets stay accessible, token-styled, and linked."""

from pathlib import Path
import re
import runpy
import shutil

import pytest

_SKILLS = Path(__file__).resolve().parents[3] / "packages/frontend/.apm/skills"
_DESIGN = _SKILLS / "kit-design-system"
_SHELL = _SKILLS / "kit-routing/assets/app-shell.tsx.template"
_USER_MENU = _SKILLS / "kit-client-auth/assets/user-menu.tsx.template"
_THEME_TOGGLE = _DESIGN / "assets/theme-toggle.tsx.template"
_ROUTER = _SKILLS / "kit-routing/assets/router.tsx.template"
_SHELL_ASSETS = (_SHELL, _USER_MENU, _THEME_TOGGLE)
_TOKENS = runpy.run_path(str(_DESIGN / "assets/check_design_tokens.py"))
_COLOR_UTILITY = re.compile(
    r"(?<![\w-])(?:[a-z-]+:)*(?:bg|text|border|outline|ring|fill|stroke)-"
    r"([a-z][a-z-]*)\b"
)
_NON_COLOR_SUFFIXES = frozenset(
    {"left", "right", "center", "sm", "base", "lg", "t", "b"}
)
_RAW_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|oklch)\(")
# The WAI-ARIA attribute name below is not a dictionary word.
# cspell:ignore haspopup


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _theme_colors() -> set[str]:
    theme = _read(_DESIGN / "assets/theme.css.template")
    return set(re.findall(r"--color-([a-z-]+):", theme)) - {"*"}


@pytest.mark.parametrize("asset", _SHELL_ASSETS, ids=lambda path: path.name)
def test_shell_assets_use_semantic_tokens_only(asset: Path, tmp_path: Path) -> None:
    text = _read(asset)
    assert _RAW_COLOR.search(text) is None
    assert "style=" not in text
    colors = {
        name for name in _COLOR_UTILITY.findall(text) if name not in _NON_COLOR_SUFFIXES
    }
    assert colors <= _theme_colors(), sorted(colors - _theme_colors())
    copy = tmp_path / asset.name.removesuffix(".template")
    shutil.copy(asset, copy)
    assert _TOKENS["scan_paths"]([copy]) == []


def test_app_shell_has_landmarks_skip_link_and_slots() -> None:
    shell = _read(_SHELL)
    for landmark in ("<header", "<nav", "<main", "<footer"):
        assert landmark in shell, landmark
    assert 'aria-label="Primary"' in shell
    assert 'aria-label="Footer"' in shell
    assert 'role="status"' in shell
    assert "Skip to content" in shell
    assert "focus-visible:" in shell
    assert 'MAIN_CONTENT_ID = "main"' in shell
    for slot in ("brand", "navigation", "actions", "footerNote", "footerLinks"):
        assert re.search(rf"\b{slot}\??: ", shell), slot


def test_user_menu_shows_the_runtime_avatar_with_initials_fallback() -> None:
    menu = _read(_USER_MENU)
    provider = _read(_USER_MENU.parent / "auth-provider.tsx.template")
    assert 'avatar: "/auth/avatar"' in provider
    assert "avatarUrl: source.avatarUrl" in provider
    assert "onError={() => setFailed(true)}" in menu
    assert "initials(name)" in menu
    assert "export function initials(displayName: string)" in menu
    for attribute in ('aria-haspopup="menu"', "aria-expanded", "aria-controls"):
        assert attribute in menu, attribute
    assert 'role="menu"' in menu
    assert 'role="menuitem"' in menu
    for key in ("Escape", "ArrowDown", "ArrowUp", "Home", "End", "Tab"):
        assert key in menu, key
    assert "Sign in" in menu
    assert "Sign out" in menu
    assert "safeReturnTo(" in menu
    assert "localStorage" not in menu


def test_theme_toggle_persists_light_dark_or_system() -> None:
    toggle = _read(_THEME_TOGGLE)
    theme = _read(_DESIGN / "assets/theme.css.template")
    assert 'THEMES = ["light", "dark", "system"] as const' in toggle
    assert "window.localStorage.getItem(THEME_STORAGE_KEY)" in toggle
    assert "window.localStorage.setItem(THEME_STORAGE_KEY" in toggle
    assert 'THEME_ATTRIBUTE = "data-theme"' in toggle
    assert "removeAttribute(THEME_ATTRIBUTE)" in toggle
    assert "setAttribute(THEME_ATTRIBUTE, theme)" in toggle
    assert "matchMedia" not in toggle
    assert "color-scheme: light dark;" in theme
    assert "light-dark(" in theme
    assert ':root[data-theme="dark"]' in theme
    assert "color-scheme: dark;" in theme
    assert "(prefers-color-scheme: dark)" in theme


def test_router_root_layout_renders_the_shell() -> None:
    router = _read(_ROUTER)
    assert 'import { AppShell } from "./app-shell";' in router
    assert 'import { UserMenu } from "./auth/user-menu";' in router
    assert 'import { ThemeToggle } from "@/components/theme-toggle";' in router
    assert "<AppShell" in router
    assert "<UserMenu />" in router
    assert "<ThemeToggle />" in router
    assert "<AuthProvider" in router


@pytest.mark.parametrize(
    ("skill", "asset"),
    [
        ("kit-routing", "assets/app-shell.tsx.template"),
        ("kit-client-auth", "assets/user-menu.tsx.template"),
        ("kit-design-system", "assets/theme-toggle.tsx.template"),
    ],
)
def test_shell_assets_are_linked_from_their_owning_skill(
    skill: str, asset: str
) -> None:
    assert f"]({asset})" in _read(_SKILLS / skill / "SKILL.md")
