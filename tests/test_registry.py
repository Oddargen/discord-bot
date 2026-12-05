"""Module discovery and selection rules."""

from __future__ import annotations

import pytest

from errors import ModuleDefinitionError
from registry import ModuleInfo, ModuleMetadata, discover_modules, select_modules

EXPECTED_MODULES = {
    "admin",
    "ai_chat",
    "automod",
    "config",
    "custom",
    "extras",
    "github",
    "logs",
    "meta",
    "moderation",
    "monitor",
    "stats",
    "tags",
    "tempvoice",
    "tickets",
    "welcome",
}


def test_discovers_shipped_modules() -> None:
    infos = discover_modules()
    assert {info.name for info in infos} == EXPECTED_MODULES
    assert [info.name for info in infos] == sorted(info.name for info in infos)
    for info in infos:
        assert info.metadata.description
        assert info.extension == f"modules.{info.name}"


def test_select_defaults_to_enabled_modules() -> None:
    infos = [
        ModuleInfo(ModuleMetadata(name="a", description="a"), "pkg.a"),
        ModuleInfo(ModuleMetadata(name="b", description="b", default_enabled=False), "pkg.b"),
    ]
    assert [info.name for info in select_modules(infos)] == ["a"]


def test_allowlist() -> None:
    infos = [
        ModuleInfo(ModuleMetadata(name="a", description="a"), "pkg.a"),
        ModuleInfo(ModuleMetadata(name="b", description="b", default_enabled=False), "pkg.b"),
    ]
    assert [info.name for info in select_modules(infos, enabled=["b"])] == ["b"]


def test_denylist_wins() -> None:
    infos = [ModuleInfo(ModuleMetadata(name="a", description="a"), "pkg.a")]
    assert select_modules(infos, enabled=["a"], disabled=["a"]) == []


def test_unknown_module_is_rejected() -> None:
    infos = [ModuleInfo(ModuleMetadata(name="a", description="a"), "pkg.a")]
    with pytest.raises(ModuleDefinitionError, match="Unknown module"):
        select_modules(infos, disabled=["nope"])
