"""Explicit catalogue selection for supported package backends."""

from __future__ import annotations

from pathlib import Path


CATALOGUE_FILES = {
    "apt": "catalog.toml",
    "pacman": "catalog-arch.toml",
}


def catalogue_path(backend: str, directory: Path | None = None) -> Path:
    try:
        filename = CATALOGUE_FILES[backend]
    except KeyError as error:
        raise ValueError(f"Unsupported package backend: {backend}") from error
    root = directory or Path(__file__).parent
    return root / filename
