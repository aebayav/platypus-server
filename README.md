# platypus-server

Tools for setting up and operating a Linux home server: one unified `platypus`
command, an interactive TUI, a web dashboard, a swappable server-role system,
a docker-compose generator, and an Ansible configuration layer.

## Quickstart

```bash
pipx install platypus-server
platypus doctor                      # pre-flight checks
platypus setup                       # interactive server setup (TUI)
platypus dashboard --generate-password  # web dashboard on http://127.0.0.1:5050
```

`platypus setup` runs **unprivileged**: it escalates each privileged step
with `sudo -n`, so do not run it under `sudo` — that would drop your home
directory and your saved settings (`~/.config/platypus`).

Prefer an automated full-server bootstrap? Download a pinned release tag,
verify its `SHA256SUMS` digest, and run:

```bash
VER=v0.3.0
curl -fsSLO "https://github.com/aebayav/platypus-server/releases/download/${VER}/bootstrap.sh"
curl -fsSLO "https://github.com/aebayav/platypus-server/releases/download/${VER}/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS
sudo env PLATYPUS_REF="$VER" bash bootstrap.sh
```

See [Server bootstrap](#server-bootstrap) for targets and options.

## Components

| Component | Command | Purpose |
|---|---|---|
| Pre-flight checks | `platypus doctor` | Verify the machine before installing anything |
| TUI setup | `platypus setup` | Interactive Linux server setup (Textual) |
| Web dashboard | `platypus dashboard` | Services, metrics, `/metrics` Prometheus exporter & container controls |
| Modules | `platypus mount`, `platypus dismount`, `platypus reconfigure`, `platypus status` | Mount, freeze and re-answer pre-built modules — several at once |
| Module SDK | `platypus module init\|lint\|list` | Scaffold, validate and inspect module templates |
| State-aware Backup | `platypus backup`, `platypus restore` | Snapshot/restore module state with hooks, SHA-256 verification & Restic |
| GitOps Reconciler | `platypus plan`, `platypus apply` | Reconcile mounted modules from a declarative `server.yml` / SOPS file |
| Fleet & Tunnels | `platypus fleet status\|apply\|tunnel` | Multi-node SSH orchestration & VPS-to-Home Tailscale Caddy tunnels |
| Compose generator | `platypus generate` | Generate docker-compose.yml and Caddyfile |
| Cloud IaC & Ansible | `infra/terraform/`, `playbooks/` | OpenTofu/Terraform + Cloud-Init provisioning & multi-distro Ansible |

The older commands — `platypus-tui`, `platypus-dashboard`,
`platypus-server`, `zero-to-server` and `platypus-doctor` — remain installed
as aliases with their previous argument surfaces.

> **Breaking change in 0.2.0:** `platypus` used to run the pre-flight doctor
> directly. It is now the unified dispatcher, so use `platypus doctor ...`
> (the standalone `platypus-doctor` alias still works).

## Requirements

- Python 3.10+
- pipx (for the recommended install) or pip
- Docker (optional: dashboard container controls, Molecule role tests)

## Server bootstrap

On the server itself, fetch `bootstrap.sh` and `SHA256SUMS` from a pinned
GitHub Release tag (avoiding unpinned `curl .../main/... | sudo bash`),
verify the SHA-256 checksum, and run it — it installs system packages
(including pipx), installs `platypus-server` into `/opt/platypus/pipx`
(`/usr/local/bin/platypus`), runs `platypus doctor`, checks out the pinned
`PLATYPUS_REF` at `/opt/platypus-server`, and runs the Ansible playbook locally
(`ansible_connection: local`):

```bash
VER=v0.3.0
curl -fsSLO "https://github.com/aebayav/platypus-server/releases/download/${VER}/bootstrap.sh"
curl -fsSLO "https://github.com/aebayav/platypus-server/releases/download/${VER}/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS
sudo env PLATYPUS_REF="$VER" bash bootstrap.sh
```

See the [support matrix](#support-matrix) for `CI-tested` vs `Best-effort`
Linux distributions.

The installation steps adapt to the kind of server with `PLATYPUS_TARGET`:

```bash
# Home server behind NAT (default): Tailscale firewall rule, no fail2ban
sudo env PLATYPUS_REF="$VER" bash bootstrap.sh

# Public VPS: fail2ban for SSH, HTTP/HTTPS opened for the reverse proxy
sudo env PLATYPUS_REF="$VER" PLATYPUS_TARGET=vps bash bootstrap.sh
```

Options:

```bash
# Development environment instead of production
sudo env PLATYPUS_REF="$VER" PLATYPUS_ENV=dev bash bootstrap.sh

# Dry run (extra arguments after `--` go to ansible-playbook)
sudo env PLATYPUS_REF="$VER" bash bootstrap.sh -- --check
```

Re-running is safe: the script re-installs/upgrades the same package
(`pipx install --force`), and once a role has been activated
(`/opt/platypus/state.yml` exists) the doctor treats busy stack ports as
warnings instead of failures.

## Pre-flight checks (`platypus doctor`)

Before touching anything, run the pre-flight checks — they verify the OS,
sudo rights, Python version, free disk and RAM, internet access, and that
the ports the stack needs (80, 443, 5050, 8080) are free:

```bash
# once the package is installed
platypus doctor

# standalone — pinned release with SHA-256 verification (no installation needed)
VER=v0.3.0
curl -fsSLO "https://github.com/aebayav/platypus-server/releases/download/${VER}/doctor.py"
curl -fsSLO "https://github.com/aebayav/platypus-server/releases/download/${VER}/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS && python3 doctor.py
```

The bootstrap above runs the same checks automatically, so a missing sudo
right or a blocked port fails **before** the installation starts instead of
halfway through. The default port list depends on the target — a VPS checks
`80,443,5050,8080`, a home server `5050,8080` (`--target` or the
`PLATYPUS_TARGET` environment variable selects it). Custom port list:

```bash
platypus doctor --ports 80,443,5050,8080,25565
```

On re-runs with the stack already up, add `--allow-busy` so ports occupied
by your own running services are warnings rather than failures (the
bootstrap passes this automatically once a role is active).

## Installation

Recommended (Linux/macOS, and Windows via pipx too):

```bash
pipx install platypus-server
# or without pipx:
pip install --user platypus-server
```

All runtime dependencies (Textual, PyYAML, Flask, Waitress, psutil) are included.

For development:

```bash
git clone https://github.com/aebayav/platypus-server.git
cd platypus-server
make setup                 # Linux/macOS/WSL: venv + dev dependencies
source .venv/bin/activate
# or on Windows:
powershell -ExecutionPolicy Bypass -File setup.ps1
.\.venv\Scripts\Activate.ps1

pip install -e ".[dev]"    # package + pytest
pytest -q
```

## Support matrix

| Distro family | Verification tier | Toolkit (`platypus` commands) | Ansible layer |
|---|---|---|---|
| Debian / Ubuntu | **CI-tested** (pytest + Molecule on Debian 12) | Supported | Supported (`ufw` + SSH hardening + `fail2ban`) |
| Fedora / RHEL | **CI-tested** (Molecule on Fedora 40) | Supported (TUI Caddy repo task targets `apt`) | Supported (`firewalld` + SSH hardening + `fail2ban`) |
| Arch, openSUSE, Alpine | **Best-effort** (untested in CI) | Package-manager & firewall branches included | `ufw` / `firewalld` + SSH hardening branches included |

## Profiles and settings

Two settings keep the interfaces from getting overwhelming. Both are
changeable in the TUI itself (**Settings**, the last entry of the main menu)
and persist in `~/.config/platypus/config.yml` (relocatable with
`PLATYPUS_CONFIG`):

| Setting | Values | Effect |
|---|---|---|
| `mode` | `simple`, `full` | `simple` shows the essentials only and hides advanced tasks (WireGuard, PostgreSQL, Redis, Nginx, Certbot, Backup) |
| `target` | `home`, `vps` | picks the relevant tasks and installation steps for a home server behind NAT or a public VPS |

Target differences at a glance:

- **home** — VPN stage (Tailscale/WireGuard) in Sequential Setup, Tailscale
  firewall rule, ports `5050,8080` checked by the doctor
- **vps** — no VPN stage (public IP already), Nginx/Certbot tasks instead of
  Tailscale, fail2ban + open HTTP/HTTPS in the Ansible run, ports
  `80,443,5050,8080` checked by the doctor

Values resolve with this precedence: **command-line flags > environment
variables (`PLATYPUS_MODE`, `PLATYPUS_TARGET`) > config file > defaults
(`full`, `home`)**. Examples:

```bash
platypus setup --mode simple --target vps
PLATYPUS_TARGET=vps platypus doctor
sudo env PLATYPUS_TARGET=vps bash bootstrap.sh
```

## Directory Structure

```
platypus-server/
├── platypus_cli/           # Unified `platypus` command (dispatcher)
├── tui/                    # Textual TUI (server setup)
│   └── settings.py         # mode (simple/full) + target (home/vps) settings
├── dashboard/              # Flask web dashboard
├── recipe/                 # Module system (mount/dismount engine)
│   └── modules/            # Built-in module templates (shipped in the package)
├── zero2server/            # docker-compose + Caddyfile generator
├── roles/                  # Ansible roles: common, security, platypus (each with molecule/)
├── playbooks/
│   └── site.yml            # Main playbook
├── inventory/
│   ├── dev/                # Development environment
│   │   ├── hosts.yml
│   │   └── group_vars/
│   └── prod/               # Production environment
│       ├── hosts.yml
│       └── group_vars/
├── scripts/                # Backup and service install scripts
├── tests/                  # pytest suite
├── doctor.py               # Pre-flight checks (platypus doctor)
├── bootstrap.sh            # One-line server installer (pipx + Ansible)
├── ansible.cfg             # Ansible configuration
├── requirements.txt         # Ansible/testing Python dependencies
├── requirements.yml        # Ansible collections
├── Makefile                # Helper commands
├── setup.ps1                # Windows dev setup script
├── .ansible-lint.yml
└── .yamllint.yml
```

The module templates (`template.yml` + `questions.yml` per module) live in
`recipe/modules/` and ship inside the Python package, so a pipx/pip install
includes them; the module system resolves them there first, with the
repository root's `roles/` as a fallback for editable checkouts.

## Ansible

The `ansible.cfg`, `playbooks/`, `inventory/` and the `roles/` directory
provide a ready-to-use configuration management environment. Ansible runs
directly on the server itself with `ansible_connection: local` — no SSH
needed. The one-line bootstrap above is the quickest way to set a server up;
the commands below are the manual equivalent for development.

The playbook applies `common`, `security` and `platypus`. The `security`
role hardens SSH and configures the host firewall (`ufw` on Debian/Arch/Alpine,
`firewalld` on RHEL/Fedora/openSUSE) for every target, then diverges:
fail2ban and open HTTP/HTTPS ports on a VPS (`-e platypus_target=vps`),
a Tailscale firewall rule on a home server (the default).

### Check the environment

```bash
ansible --version
```

### Ping the local environment

```bash
ansible localhost -i inventory/dev -m ping
```

### Run the playbook

Use `-i inventory/dev` on a development box or `-i inventory/prod` on the
production server:

```bash
# Syntax check
ansible-playbook --syntax-check playbooks/site.yml -i inventory/dev

# Dry run
ansible-playbook playbooks/site.yml -i inventory/dev --check

# Real run
ansible-playbook playbooks/site.yml -i inventory/dev
```

### Lint

```bash
ansible-lint
```

### Role testing (Molecule)

```bash
cd roles/common
molecule test
```

## Creating a New Ansible Role

```bash
ansible-galaxy role init roles/new-role
```

Add the generated role to the `roles:` list in `playbooks/site.yml`.

## Secrets (Vault)

To encrypt sensitive variables:

```bash
ansible-vault encrypt_string 'secret-value' --name 'db_password'
```

Add the encrypted value to the relevant `group_vars` file and run with:

```bash
ansible-playbook playbooks/site.yml -i inventory/dev --ask-vault-pass
```

## TUI (`platypus setup`)

A Textual-based TUI for configuring a Linux server interactively. It covers:

- **Docker + Docker Compose** — installation via the official convenience script
- **Caddy Reverse Proxy** — installation from the official apt repository
- **SSH Hardening** — disable password/root login via a drop-in config
- **UFW Firewall** — safe defaults with SSH/HTTP/HTTPS allowed
- **Tailscale / WireGuard** — secure remote access

The first menu entry, **Sequential Setup (step-by-step)**, runs the full setup
in a safe order — Docker → Caddy → SSH hardening → UFW → VPN. It asks for
confirmation before the SSH and UFW stages and lets you pick Tailscale,
WireGuard, or skip the VPN stage entirely. On a VPS there is no VPN stage
(the server already has a public IP); the exact task list follows the
`target`/`mode` settings — see [Profiles and settings](#profiles-and-settings).

### Install and run

```bash
# after pipx install platypus-server
platypus setup
# or, with explicit settings (flags > env vars > saved config)
platypus setup --mode simple --target vps
```

Or without installing:

```bash
python -m tui
```

Run it as your normal user — the TUI escalates privileged steps itself via
`sudo -n` (passwordless sudo is required; `platypus doctor` checks for it).

> The TUI performs **real system changes**. Run it directly on the Linux server
> you want to configure — it is not intended for Windows hosts.

## Web Dashboard (`platypus dashboard`)

A web dashboard (Flask + Waitress + psutil) for the local server. Because the
dashboard controls Docker containers and systemd units, **there is no default
password**: startup refuses unless `DASHBOARD_PASSWORD_HASH` (recommended) or
`DASHBOARD_PASSWORD` is set, or `--generate-password` is passed to create a
one-time random password. By default it binds to `127.0.0.1:5050` — expose it
remotely through Caddy (HTTPS) or Tailscale rather than raw HTTP on `0.0.0.0`:

- **Services** — Portainer, Uptime Kuma, and your own projects (up/down status)
- **System** — CPU, memory, disk usage, temperatures and metric history
- **Containers** — list, run, start/stop/restart, remove, logs, stats, images
- **Compose** — manage docker compose stacks
- **Systemd** — service status and control
- **Firewall** — UFW rule overview
- **Roles** — active and dormant server roles

A public `/health` endpoint reports `ok` / `degraded` for monitoring tools.

### Configure services

Edit `dashboard/services.py` to list your services:

```python
SERVICES = [
    {"name": "Portainer", "url": "http://localhost:9000"},
    {"name": "Uptime Kuma", "url": "http://localhost:3001"},
    {"name": "My App", "url": "http://localhost:8080"},
]
```

### Run

```bash
# Generate a password hash and start on loopback (127.0.0.1:5050 by default)
export DASHBOARD_PASSWORD_HASH="$(platypus dashboard --hash-password 'change-me-strong')"
platypus dashboard

# Or generate a one-time random password printed to stderr
platypus dashboard --generate-password
```

Then open http://127.0.0.1:5050 (or forward over SSH: `ssh -L 5050:127.0.0.1:5050 user@server`).

### Run as a systemd service (auto-start on boot)

```bash
sudo ./scripts/install-dashboard-service.sh
```

On first install, this creates `/etc/platypus/dashboard.env` (`0640`) with a
random `DASHBOARD_SECRET_KEY` and a hashed random initial password (printed once
to stdout), and registers a sandboxed `platypus-dashboard.service` bound to
`127.0.0.1:5050`:

```bash
systemctl status platypus-dashboard
```

## Modules (`platypus mount` / `platypus dismount`)

The module system lets one server serve several purposes, one mounted
module at a time or several together — without idle services. Each
module is defined by two files under `recipe/modules/<name>/`:

- `template.yml` — docker-compose template, hooks, declared `ports:`
  claims, `weight: main|companion` label, and an optional Caddy route
- `questions.yml` — questions asked during first-time setup (with
  enforced value ranges)

### Built-in modules

| Module | Image | Weight | Description |
|---|---|---|---|
| `minecraft-server` | itzg/minecraft-server | main | Minecraft Java Edition with RCON-safe shutdown |
| `storage-nextcloud` | nextcloud:28-apache + mariadb:10.11 | main | Personal cloud storage |
| `storage-samba` | dperson/samba | companion | SMB/CIFS file sharing |
| `pihole` | pihole/pihole | companion | Network-wide ad blocking (DNS sinkhole) |
| `syncthing` | syncthing/syncthing | companion | File synchronization between devices |
| `jellyfin` | jellyfin/jellyfin | main | Media server (movies, TV, music) |
| `assetto-corsa` | germanrcuriel/assetto-corsa-server | main | Assetto Corsa dedicated racing server |
| `monitoring` | prom/prometheus + grafana/grafana-oss | companion | Prometheus + Grafana observability stack scraping `/metrics` |
| `ptyp` | ghcr.io/aebayav/ptyp:0.1.0 + postgres:16-alpine | main | Multi-sector energy infrastructure project & progress-payment platform (ENH, EDAŞ, GES, RES, TM) |

`weight` is a recommendation label only: `companion` modules are light
and port-conflict-free — good always-on candidates next to a heavier
`main` module.

### Usage

```bash
# Mount a module (prompts for answers on first run)
platypus mount minecraft-server

# Companions keep running — several modules may be mounted together
platypus mount pihole

# Stop and freeze exactly one module (its data and answers stay)
platypus dismount minecraft-server

# Re-answer a module's questions and apply (live when mounted)
platypus reconfigure syncthing

# Show mounted set, dormant modules and transition history
platypus status
```

### Multi-instance mounts (`--as` / `<module>@<instance>`)

To run multiple isolated instances of the same module on a single server (for example, separate ENH and GES/RES deployments or per-customer stacks), pass `--as <name>` (or `<module>@<name>` directly):

```bash
# Mount two isolated PTYP instances on different ports & domains
platypus mount ptyp --as enh     # -> ptyp@enh (containers: platypus-ptyp-enh*)
platypus mount ptyp --as gesres  # -> ptyp@gesres (containers: platypus-ptyp-gesres*)

# Manage each instance independently
platypus reconfigure ptyp@gesres
platypus dismount ptyp@enh
platypus backup                  # runs pre_backup hooks per instance
```

Each instance gets its own runtime directory (`/opt/platypus/roles/<module>@<instance>`), Docker Compose project (`-p <module>-<instance>`), `{instance}` placeholder for unique container names/hooks, independent port claims, and its own Caddy route section.

`platypus switch <module>` still works as a **deprecated alias of
mount** — it is additive, not replacing.

A mount validates the module's answers and its declared port claims
against the mounted set **before touching anything**: a conflict (say,
two modules claiming port 53) is refused with a pointer at
`platypus reconfigure`, and the pre-flight also refuses invalid
answers (e.g. out-of-range ports). During the mount, the new module's
`docker-compose.yml` is rendered from the template and answers, the
stack is started, its Caddy section is added, and the state is recorded
in `/opt/platypus/state.yml`. Existing answers are reused on later
mounts, and an atomic lock with real rollback protects against
interrupted operations. Dismount runs the module's `pre_remove` hooks
(e.g. RCON save for Minecraft) before stopping the stack.

Runtime data lives under `/opt/platypus/roles/<module>/` (`answers.yml`,
`docker-compose.yml`, bind-mounted `./data`). The module system targets
Linux hosts.

## DevOps & Platform Workflows

### Authoring & Linting Modules (`platypus module`)

```bash
platypus module list
platypus module init my-service
platypus module lint
```

See [docs/modules.md](docs/modules.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

### State-Aware Backups (`platypus backup` / `platypus restore`)

Runs `pre_backup` / `post_backup` module hooks, writes a SHA-256 `manifest.json`, and supports both `.tar.gz` archives and encrypted **Restic** repositories:

```bash
platypus backup --dest /var/backups/platypus --keep 7
RESTIC_PASSWORD=... platypus backup --backend restic --repo s3:s3.amazonaws.com/my-bucket
platypus restore /var/backups/platypus/platypus-backup-all-20261127-120000.tar.gz
```

### Declarative GitOps (`platypus plan` / `platypus apply`)

Define desired server state in YAML (supports `${ENV_VAR}` expansion and `*.sops.yml` decryption via SOPS):

```bash
platypus plan -f examples/server.yml --detailed-exitcode
platypus apply -f examples/server.yml
```

### Multi-Node Fleet & Tailscale Tunnels (`platypus fleet`)

Manage multiple nodes over SSH and route public VPS domains over Tailscale to private home-server modules:

```bash
platypus fleet status -f examples/fleet.yml
platypus fleet apply -f examples/fleet.yml --node edge-vps --spec examples/server.yml
platypus fleet tunnel -f examples/fleet.yml --apply
```

### Cloud Provisioning (OpenTofu / Terraform)

Provision a hardened VPS on Hetzner Cloud or DigitalOcean with Cloud-Init running `bootstrap.sh` and `platypus apply` on first boot — see [docs/terraform.md](docs/terraform.md).

## Compose generator (`platypus generate`)

An interactive CLI that generates a personalized `docker-compose.yml` plus a
`Caddyfile` by asking which services you want, your domain, and whether to
enable HTTPS. Available services in the catalog: Portainer, Uptime Kuma,
Caddy, Watchtower, PostgreSQL and Redis.

```bash
platypus generate
```

Answer the prompts — it writes `docker-compose.yml` and, when Caddy is
selected, a `Caddyfile` with subdomain routes (e.g. `portainer.example.com`)
and automatic Let's Encrypt HTTPS.

Useful flags: `--run` starts the stack right away with `docker compose up -d`,
`--install-cron` installs a daily cron job that restarts Watchtower, and
`--out-dir DIR` sets the output directory.

## Scripts

| Script | Purpose |
|---|---|
| `bootstrap.sh` | One-line installer: system packages + pipx package + doctor + Ansible playbook |
| `scripts/backup.sh` | Archives `BACKUP_DIRS` to `BACKUP_DEST`, keeps `BACKUP_RETENTION` days of backups, optional S3 upload (`S3_BUCKET`) |
| `scripts/install-backup-cron.sh` | Installs the `/etc/cron.d/platypus-backup` cron job |
| `scripts/install-dashboard-service.sh` | Registers `platypus-dashboard.service` (starts on boot) |

Run a backup directly:

```bash
sudo ./scripts/backup.sh
```

## Testing & CI

A GitHub Actions workflow (`.github/workflows/ci.yml`) runs on every push to
main and every pull request:

- `lint` — `ruff check .`, `platypus module lint`, `ansible-playbook --syntax-check`,
  `ansible-lint`, `yamllint`, `bash -n`, and `shellcheck`
- `test` — the pytest suite on Python 3.10, 3.11, 3.12 and 3.13
- `molecule` — executes Molecule role scenarios (`common`, `security`, `platypus`)
  on both **Debian 12** and **Fedora 40** containers
- `security_scan` — Trivy vulnerability, secret, and IaC misconfiguration scan
- `package` — builds the wheel, installs it into a clean venv, imports every
  tool and verifies all nine built-in module templates ship inside the package

To run the same checks locally:

```bash
pip install -e ".[dev]"
pip install -r requirements.txt
pytest -q
platypus module lint
ansible-galaxy collection install -r requirements.yml -p collections
ansible-playbook --syntax-check playbooks/site.yml -i inventory/dev
ansible-lint
yamllint .
```

To run a Molecule scenario locally (requires Docker):

```bash
cd roles/security
MOLECULE_DISTRO_IMAGE=geerlingguy/docker-fedora40-ansible:latest molecule test
```

## Releases (maintainers)

Pushing a tag (`v*`) triggers `.github/workflows/release.yml`: it builds the
sdist and wheel, generates `SHA256SUMS` covering `bootstrap.sh`, `doctor.py`,
and `dist/*`, attaches them to the GitHub Release, and publishes the package to
PyPI via [trusted publishing](https://docs.pypi.org/trusted-publishers/). Until
the trusted publisher is configured for this repository, build and upload
manually:

```bash
python -m build
twine upload dist/*
```

## Notes

- Ansible runs on the server itself via `ansible_connection: local` — there is no SSH or remote inventory to configure.
- Pick environment variables with `-i inventory/dev` (development) or `-i inventory/prod` (production).
- Collections are installed into `./collections` and are not committed to git (see `.gitignore`).
- `roles/` holds the three Ansible roles (`common`, `security`, `platypus`); the nine built-in module templates ship inside the Python package at `recipe/modules/`.
