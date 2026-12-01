"""Packaged module templates: discovery, packaged-first resolution, fallback."""

import pytest

import recipe.model as model

EXPECTED_ROLES = [
    "assetto-corsa",
    "jellyfin",
    "minecraft-server",
    "monitoring",
    "pihole",
    "ptyp",
    "storage-nextcloud",
    "storage-samba",
    "syncthing",
]


def test_builtin_roles_match_readme():
    assert model.builtin_roles() == EXPECTED_ROLES


def test_every_builtin_role_ships_both_files():
    for name in model.builtin_roles():
        d = model.role_dir(name)
        assert (d / "template.yml").is_file(), name
        assert (d / "questions.yml").is_file(), name


def test_role_dir_prefers_packaged_dir(tmp_path, monkeypatch):
    packaged = tmp_path / "packaged"
    (packaged / "demo").mkdir(parents=True)
    (packaged / "demo" / "template.yml").write_text("a: 1\n", encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "demo").mkdir(parents=True)
    (repo / "demo" / "template.yml").write_text("a: 2\n", encoding="utf-8")
    monkeypatch.setattr(model, "PACKAGED_MODULES_DIR", packaged)
    monkeypatch.setattr(model, "REPO_ROLES_DIR", repo)
    assert model.role_dir("demo") == packaged / "demo"


def test_role_dir_falls_back_to_repo_dir(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "demo").mkdir(parents=True)
    (repo / "demo" / "template.yml").write_text("a: 1\n", encoding="utf-8")
    monkeypatch.setattr(model, "PACKAGED_MODULES_DIR", tmp_path / "empty")
    monkeypatch.setattr(model, "REPO_ROLES_DIR", repo)
    assert model.role_dir("demo") == repo / "demo"


def test_role_dir_unknown_role_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(model, "PACKAGED_MODULES_DIR", tmp_path / "a")
    monkeypatch.setattr(model, "REPO_ROLES_DIR", tmp_path / "b")
    with pytest.raises(FileNotFoundError):
        model.role_dir("nope")


def test_multi_instance_ref_and_ptyp_compose_isolation():
    from recipe.renderer import render_compose

    assert model.parse_instance_ref("ptyp") == ("ptyp", None)
    assert model.parse_instance_ref("ptyp@enh") == ("ptyp", "enh")
    assert model.instance_slug("ptyp") == "ptyp"
    assert model.instance_slug("ptyp@gesres") == "ptyp-gesres"

    with pytest.raises(ValueError):
        model.parse_instance_ref("ptyp@BAD_NAME!")

    assert model.role_dir("ptyp@enh") == model.role_dir("ptyp")

    base_answers = {
        "domain": "enh.example.com",
        "http_port": 3000,
        "image": "ghcr.io/aebayav/ptyp:0.1.0",
        "admin_user": "admin",
        "admin_password": "secret",
        "db_name": "ptyp_enh",
        "db_user": "ptyp_app",
        "db_password": "dbpass",
        "jwt_secret": "x" * 32,
        "ocr_url": "",
        "ocr_api_token": "",
        "enabled_sectors": "enh,edas,tm",
        "demo_mode": "false",
    }
    enh_yml = render_compose("ptyp@enh", base_answers)
    ges_yml = render_compose("ptyp@gesres", {
        **base_answers,
        "domain": "gesres.example.com",
        "http_port": 3002,
        "db_name": "ptyp_gesres",
        "enabled_sectors": "ges,res",
    })
    assert "container_name: platypus-ptyp-enh" in enh_yml
    assert "container_name: platypus-ptyp-enh-db" in enh_yml
    assert 'ENABLED_SECTORS: "enh,edas,tm"' in enh_yml
    assert "container_name: platypus-ptyp-gesres" in ges_yml
    assert "container_name: platypus-ptyp-gesres-db" in ges_yml
    assert 'ENABLED_SECTORS: "ges,res"' in ges_yml
