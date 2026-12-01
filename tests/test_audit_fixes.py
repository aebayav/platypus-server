"""Tests pinning the 4 security, CI-alignment, supply-chain, and docs audit fixes."""

from pathlib import Path
import pytest
import yaml

from dashboard import app as dash_app, auth
from recipe.model import builtin_roles


# --- Audit #1: No default dashboard password & loopback default bind ---
def test_dashboard_refuses_login_and_startup_without_configured_password(monkeypatch, capsys):
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.delenv("DASHBOARD_PASSWORD_HASH", raising=False)
    monkeypatch.setattr(auth, "_GENERATED_RUNTIME_HASH", None, raising=False)

    assert auth.has_configured_credentials() is False
    assert auth.check_credentials("admin", "platypus") is False
    assert auth.check_credentials("admin", "") is False

    # CLI startup without password or --generate-password must refuse (SystemExit 1)
    with pytest.raises(SystemExit) as exc:
        dash_app.main(["--port", "5050"])
    assert exc.value.code == 1
    assert "DASHBOARD_PASSWORD" in capsys.readouterr().err


def test_dashboard_generate_password_flag_provisions_ephemeral_hash(monkeypatch, capsys):
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.delenv("DASHBOARD_PASSWORD_HASH", raising=False)
    monkeypatch.setattr(auth, "_GENERATED_RUNTIME_HASH", None, raising=False)

    # Stub server loop so main() returns after provisioning credentials
    monkeypatch.setattr(dash_app.app, "run", lambda **kw: None)
    dash_app.main(["--dev", "--generate-password"])
    err_out = capsys.readouterr().err
    assert "Generated one-time dashboard password" in err_out
    assert auth.has_configured_credentials() is True


def test_dashboard_default_host_is_loopback(monkeypatch):
    monkeypatch.delenv("DASHBOARD_HOST", raising=False)
    ns = dash_app.parse_dashboard_args([])
    assert ns.host == "127.0.0.1"


# --- Audit #2: Zero README contradictions & exact module count parity ---
def test_readme_has_no_contradictions_or_stale_module_counts():
    readme = Path("README.md").read_text(encoding="utf-8")
    assert "admin` / `platypus" not in readme
    assert "Debian-family\nsystems only" not in readme
    assert "Debian-family systems only" not in readme
    assert "seven role templates" not in readme
    assert "seven module templates" not in readme
    assert "run on demand" not in readme

    # Support matrix distinguishes CI-tested from Best-effort
    assert "CI-tested" in readme
    assert "Best-effort" in readme


# --- Audit #3: Multi-distro Molecule CI matrix (Debian + Fedora) & full wheel check ---
def test_ci_runs_debian_and_fedora_molecule_and_verifies_all_builtin_modules():
    ci_raw = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    ci = yaml.safe_load(ci_raw)

    mol_matrix = ci["jobs"]["molecule"]["strategy"]["matrix"]
    distro_str = str(mol_matrix)
    assert "debian12" in distro_str
    assert "fedora40" in distro_str

    for role in builtin_roles():
        assert f'"{role}"' in ci_raw, f"CI wheel smoke test missing built-in module {role!r}"


# --- Audit #4: Tag-pinned install + SHA256SUMS release + pinned ptyp image ---
def test_pinned_install_checksums_and_ptyp_version_tag():
    readme = Path("README.md").read_text(encoding="utf-8")
    assert "raw.githubusercontent.com/aebayav/platypus-server/main/bootstrap.sh | sudo bash" not in readme
    assert "raw.githubusercontent.com/aebayav/platypus-server/main/doctor.py | python3" not in readme
    assert "sha256sum" in readme
    assert "SHA256SUMS" in readme
    assert "ptyp:latest" not in readme

    ptyp_q = yaml.safe_load(
        Path("recipe/modules/ptyp/questions.yml").read_text(encoding="utf-8")
    )
    img_q = next(q for q in ptyp_q["questions"] if q["id"] == "image")
    assert not str(img_q["default"]).endswith(":latest")

    rel_raw = Path(".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "SHA256SUMS" in rel_raw
    assert "bootstrap.sh" in rel_raw
    assert "doctor.py" in rel_raw
