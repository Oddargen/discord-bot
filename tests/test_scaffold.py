"""The module scaffold produces importable, lint-clean modules."""

from __future__ import annotations

from pathlib import Path

import pytest

from discord_bot.scaffold import class_name_for, create_module, module_files, validate


def test_class_name() -> None:
    assert class_name_for("alerts") == "AlertsCog"
    assert class_name_for("auto_mod") == "AutoModCog"


def test_module_files_compile() -> None:
    files = module_files("alerts", "Sends alerts")
    assert set(files) == {"__init__.py", "cog.py"}
    for filename, content in files.items():
        compile(content, filename, "exec")


def test_database_module_files_compile() -> None:
    files = module_files("alerts", "Sends alerts", with_database=True)
    assert set(files) == {"__init__.py", "cog.py", "migrations.py"}
    assert "MIGRATIONS" in files["__init__.py"]
    for filename, content in files.items():
        compile(content, filename, "exec")


def test_create_module(tmp_path: Path) -> None:
    directory = create_module(tmp_path, "alerts", "Sends alerts")
    assert directory == tmp_path / "src" / "discord_bot" / "modules" / "alerts"
    assert (directory / "__init__.py").is_file()
    assert (directory / "cog.py").is_file()
    assert not (directory / "migrations.py").exists()


def test_create_module_refuses_to_overwrite(tmp_path: Path) -> None:
    create_module(tmp_path, "alerts", "Sends alerts")
    with pytest.raises(FileExistsError):
        create_module(tmp_path, "alerts", "Sends alerts")
    create_module(tmp_path, "alerts", "Sends alerts", force=True)


@pytest.mark.parametrize("name", ["Alerts", "1alerts", "a", "bad-name", "bad name"])
def test_invalid_names(name: str) -> None:
    with pytest.raises(ValueError):
        validate(name, "description")


def test_invalid_description() -> None:
    with pytest.raises(ValueError):
        validate("alerts", "  ")
