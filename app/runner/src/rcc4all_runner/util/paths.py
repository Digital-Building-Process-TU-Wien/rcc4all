"""Shared helpers for writing runner output files to disk.

Node outputs are written into the workflow's output directory. User-supplied
filenames (from node ``settings``) must never escape that directory, so they
are reduced to their final path component before being joined and the result is
checked to stay inside it.
"""

from __future__ import annotations

from pathlib import Path


def output_file_path(
    output_dir: Path,
    filename: str,
    default: str = "output.ifc",
) -> Path:
    """Resolve ``filename`` inside ``output_dir``, traversal-safe.

    Any directory component in ``filename`` (``/`` or ``\\`` or an absolute
    path) is stripped so it cannot escape ``output_dir``. Empty, whitespace,
    ``.`` and ``..`` names fall back to ``default``. The returned path is
    absolute and guaranteed to be inside ``output_dir``.
    """
    cleaned = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if cleaned in ("", ".", ".."):
        cleaned = default
    output_dir = output_dir.resolve()
    path = (output_dir / cleaned).resolve()
    if not path.is_relative_to(output_dir):
        raise ValueError(
            f"output filename '{filename}' would be written outside the "
            f"output directory '{output_dir}'."
        )
    return path
