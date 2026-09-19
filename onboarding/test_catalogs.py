from pathlib import Path

import pytest

from .catalogs import catalogue_path
from .software import load_catalog


def test_catalogues_select_explicit_backends() -> None:
    root = Path(__file__).parent
    assert catalogue_path("apt", root).name == "catalog.toml"
    arch_apps = load_catalog(catalogue_path("pacman", root))
    assert arch_apps
    assert {app.backend for app in arch_apps} == {"pacman"}
    assert next(app for app in arch_apps if app.id == "chromium").package == "chromium"


def test_unknown_catalogue_backend_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported package backend"):
        catalogue_path("dnf")
