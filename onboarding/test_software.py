from pathlib import Path

import pytest

from .software import Transaction, load_catalog, package_command, plan_install


def test_catalog_loads() -> None:
    apps = load_catalog(Path(__file__).with_name("catalog.toml"))
    assert {app.id for app in apps} >= {"firefox", "vlc", "thunderbird"}


def test_transaction_uses_fixed_argv() -> None:
    transaction = Transaction("apt", ("vlc", "gimp"))
    assert transaction.argv("pkexec") == ["pkexec", "apt-get", "install", "-y", "vlc", "gimp"]


def test_pacman_transaction_uses_fixed_argv() -> None:
    transaction = Transaction("pacman", ("vlc", "gimp"))
    assert transaction.argv("pkexec") == ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "vlc", "gimp"]


def test_unknown_backend_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported package backend"):
        package_command("dnf", ("vlc",))
    with pytest.raises(ValueError, match="Unsupported package backend"):
        plan_install((), (), "dnf")


@pytest.mark.parametrize("backend", ["apt", "pacman"])
@pytest.mark.parametrize("package", ["--allow-unauthenticated", "-oDebug::RunScripts=1", "", "vlc;reboot", "/tmp/package.deb", None])
def test_transaction_rejects_options_and_unreviewed_package_values(backend, package):
    with pytest.raises(ValueError, match="Invalid package name"):
        Transaction(backend, (package,)).argv("pkexec")


def test_catalog_rejects_package_manager_option(tmp_path):
    path = tmp_path / "catalog.toml"
    path.write_text('''[[apps]]
id="bad"
name="bad"
group="optional"
description="invalid option"
backend="apt"
package="--allow-unauthenticated"
probe="bad"
state="optional"
''')
    with pytest.raises(ValueError, match="Invalid package name"):
        load_catalog(path)
