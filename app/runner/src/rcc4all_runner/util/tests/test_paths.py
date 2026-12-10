from __future__ import annotations

from pathlib import Path

from rcc4all_runner.util.paths import output_file_path


def test_output_file_path_strips_directory_components(tmp_path: Path) -> None:
    assert (
        output_file_path(tmp_path, "../../evil.ifc")
        == (tmp_path / "evil.ifc").resolve()
    )


def test_output_file_path_handles_backslash_separators(tmp_path: Path) -> None:
    assert output_file_path(tmp_path, "..\\evil.ifc").name == "evil.ifc"


def test_output_file_path_keeps_absolute_names_inside_output_dir(
    tmp_path: Path,
) -> None:
    absolute = (tmp_path / "nested" / "x.ifc").resolve()
    path = output_file_path(tmp_path, str(absolute))
    assert path.is_relative_to(tmp_path.resolve())
    assert path.name == "x.ifc"


def test_output_file_path_falls_back_for_blank_and_dot_names(tmp_path: Path) -> None:
    for name in ("", ".", ".."):
        assert (
            output_file_path(tmp_path, name, default="out.ifc")
            == (tmp_path / "out.ifc").resolve()
        )


def test_output_file_path_is_absolute(tmp_path: Path) -> None:
    assert output_file_path(tmp_path, "down.ifc").is_absolute()
