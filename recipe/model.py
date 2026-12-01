"""Core data models for the recipe / role system."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
import re
from typing import Any


# ---------------------------------------------------------------------------
# Shutdown
# ---------------------------------------------------------------------------

class ShutdownStrategy(str, Enum):
    """How to gracefully stop a role's containers."""
    RCON   = "rcon"    # Game servers with RCON support (Minecraft, etc.)
    SIGNAL = "signal"  # docker stop — SIGTERM then SIGKILL


@dataclass(frozen=True)
class ShutdownConfig:
    """Describes how to gracefully stop the containers for a role."""
    strategy:      ShutdownStrategy   = ShutdownStrategy.SIGNAL
    container:     str                = ""   # Docker container name
    save_commands: tuple[str, ...]    = ()   # e.g. ("save-all",)
    stop_commands: tuple[str, ...]    = ()   # e.g. ("stop",)
    timeout:       int                = 30   # Seconds before forced kill


# ---------------------------------------------------------------------------
# Role definition
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Question:
    """A single TUI prompt inside a role's questions.yml."""
    id:       str
    label:    str
    type:     str            # "text" | "integer" | "select" | "confirm"
    default:  Any  = None
    choices:  tuple[str, ...] = ()
    validate: str | None = None
    required: bool = False


@dataclass(frozen=True)
class Role:
    """Parsed representation of a role template (template.yml + questions.yml)."""
    name:             str
    version:          str
    description:      str
    questions:        tuple[Question, ...]
    shutdown:         ShutdownConfig
    hooks:            dict[str, tuple[str, ...]]
    compose_template: str
    source_path:      Path    # Absolute path to the template.yml file


# ---------------------------------------------------------------------------
# Runtime answers & state
# ---------------------------------------------------------------------------

@dataclass
class Answers:
    """User responses collected by the TUI, saved to answers.yml."""
    role:        str
    answered_at: datetime
    answers:     dict[str, Any]


@dataclass
class HistoryEntry:
    """One row in state.yml → history list."""
    role:           str
    activated_at:   datetime
    deactivated_at: datetime | None = None


@dataclass
class State:
    """Full contents of /opt/platypus/state.yml (schema v2)."""

    schema_version:  str
    mounted:          list[str]
    history:          list[HistoryEntry]


# ---------------------------------------------------------------------------
# Well-known paths
# ---------------------------------------------------------------------------

PLATYPUS_DIR:       Path = Path("/opt/platypus")
PLATYPUS_ROLES_DIR: Path = PLATYPUS_DIR / "roles"
STATE_FILE:         Path = PLATYPUS_DIR / "state.yml"

# Built-in module templates. PACKAGED_MODULES_DIR ships inside the wheel
# (recipe/modules/); REPO_ROLES_DIR is the repo-root roles/ directory, used as
# a fallback in editable checkouts.
PACKAGED_MODULES_DIR: Path = Path(__file__).parent / "modules"
REPO_ROLES_DIR: Path = Path(__file__).parent.parent / "roles"


_INSTANCE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


def parse_instance_ref(ref: str) -> tuple[str, str | None]:
    """Split a module reference into ``(base_role, instance_name)``.

    Examples::
        "ptyp"        -> ("ptyp", None)
        "ptyp@enh"    -> ("ptyp", "enh")
        "ptyp@gesres" -> ("ptyp", "gesres")
    """
    if "@" not in ref:
        return ref, None
    parts = ref.split("@")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(
            f"invalid module instance reference {ref!r} (expected '<module>@<instance>')"
        )
    base_role, inst = parts[0].strip(), parts[1].strip()
    if not _INSTANCE_NAME_RE.match(inst):
        raise ValueError(
            f"invalid instance name {inst!r} in {ref!r}: use lowercase letters, digits, and hyphens"
        )
    return base_role, inst


def instance_slug(ref: str) -> str:
    """Return a Docker-safe slug for *ref* (e.g. ``'ptyp@enh'`` -> ``'ptyp-enh'``)."""
    base_role, inst = parse_instance_ref(ref)
    return f"{base_role}-{inst}" if inst else base_role


def role_dir(role_name: str) -> Path:
    """Return the directory defining *role_name*'s template.yml.

    Supports multi-instance refs like ``ptyp@enh`` by resolving the base module
    directory (``ptyp``). The packaged directory wins; the repo-root fallback
    is checked second.
    """
    base_role, _ = parse_instance_ref(role_name)
    for base in (PACKAGED_MODULES_DIR, REPO_ROLES_DIR):
        candidate = base / base_role
        if (candidate / "template.yml").is_file():
            return candidate
    raise FileNotFoundError(f"no template.yml found for role {role_name!r}")


def builtin_roles() -> list[str]:
    """Sorted names of all built-in roles found in either source dir."""
    names: set[str] = set()
    for base in (PACKAGED_MODULES_DIR, REPO_ROLES_DIR):
        if base.is_dir():
            names |= {
                entry.name
                for entry in base.iterdir()
                if (entry / "template.yml").is_file()
            }
    return sorted(names)

