<h1 align="center">BRUH Minecraft</h1>

<p align="center">
  A complete Minecraft server add-on for Home Assistant — ingress panel,
  cross-play, per-world settings, git backups, deep HA integration.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/arch-amd64%20%7C%20aarch64-blue" alt="Architectures" />
  <img src="https://img.shields.io/badge/Java-25-orange" alt="Java 25" />
  <img src="https://img.shields.io/badge/status-stable-brightgreen" alt="Status" />
  <img src="https://img.shields.io/badge/Bedrock-cross--play-9cf" alt="Bedrock cross-play" />
</p>

> 📖 **Full documentation** — [bruhautomation.com/bruh-minecraft](https://www.bruhautomation.com/bruh-minecraft/)  ·  **Full reference** — [DOCS.md](DOCS.md)  ·  **Plugin commands** — [PLUGINS.md](PLUGINS.md)  ·  **Changelog** — [CHANGELOG.md](CHANGELOG.md)

---

## Why this add-on

| You want… | This add-on gives you… |
|-----------|-----------------------|
| **A Paper server in one click** | Auto-resolves the latest stable build, caches the jar, applies Aikar's JVM flags. |
| **Bedrock kids on the same world** | Geyser + Floodgate auto-installed; LAN discovery via host networking. |
| **Multiple independent worlds** | Per-world `server.properties`; one click switches active world. |
| **Backups you can actually trust** | Incremental git snapshots every hour, restore any commit from the UI. |
| **No "I broke it" terror** | Crash auto-restart (rate-limited), graceful saves on shutdown, one-shot in-UI rollback. |
| **Add-ons for every device** | Browse Modrinth for plugins, data packs and resource packs and add them in one press — they run on the server, so iPads and consoles get them too. |
| **It just works on Home Assistant** | Native ingress panel + auto-discovered HA integration with sensors and services — and with brAIn, "teleport Emma to Dad" from a voice assistant. |

---

## Quick start

1. **Add the repository** in Home Assistant → **Settings → Add-ons → ⋮ → Repositories**:
   ```
   https://github.com/bruhautomation/BRUH-HA-Apps
   ```
2. Install **BRUH Minecraft** and **Start** it.
3. Open the sidebar **Minecraft** entry. The **Welcome wizard** walks you through the EULA, online/offline mode, and server type. Click *Start the server* — that's it.

> The wizard is the only setup step. After it finishes the server boots and the panel takes over.

---

## What you get

### 🎮 Cross-play out of the box
Bedrock clients (iOS, Android, Xbox, Switch, PlayStation, Win10/11) join the
same world as Java players. Geyser + Floodgate install automatically, with
sensible auth defaults that match your world's `online-mode`. Devices on the
LAN auto-discover the server in Minecraft's **Friends** tab — no IP entry.

### 🌍 Independent worlds
Every world has its own `server.properties`. A creative sandbox and a hard
survival can coexist; switching loads each world's own gamemode, difficulty,
world-gen, whitelist, view distance, and so on. The **Worlds** tab handles
create / switch / delete / **import-from-zip** in one click.

### 🛠️ A real management panel
The ingress panel is the heart of it:

- **Dashboard** — live status, TPS, player list, latency, *Tune for my hardware* recommender, health badge (`● healthy / degraded / struggling`).
- **Console** — live JVM log with colour-coded levels and a command input.
- **Players** — op/deop/kick/ban/whitelist by click.
- **Server Properties** — every editable per-world key; difficulty, gamemode, and whitelist apply live via RCON.
- **Add-ons** — everything in the world on one screen (plugins, data packs, mods, resource packs), what is working and what needs a restart, server software and Geyser versions with one-press updates, and a Modrinth browser with batch add.
- **Backups** — browse git snapshots and tar archives; restore by SHA.
- **Worlds** — switch / create / **import** worlds.

### 🔌 Home Assistant integration
An auto-discovered `bruh_minecraft` integration ships sensors and services:

| Surface | What you get |
|---------|--------------|
| **Sensors** | online players, max players, TPS (1m/5m/15m), latency, uptime, version, MOTD, difficulty, gamemode, server type |
| **Binary sensors** | server online, RCON reachable |
| **Buttons** | Backup, Restart, Stop, Save |
| **Services** | `rcon_command`, `say`, `give`, `teleport`, `set_gamemode`, `set_weather`, `set_time`, `get_status`, `backup_now`, `restart_server`, `stop_server`, `op_player`, `deop_player`, `kick_player`, `ban_player`, `pardon_player`, `whitelist_add`, `whitelist_remove`, and the add-on browser (`list_addons`, `search_addons`, `install_addon`, `remove_addon`) — each returns the server's reply |

### ♻️ Safety & operations
- Crash auto-restart with rate limiting (5 restarts per 5 minutes before bailing).
- Graceful shutdown — `save-all flush` + RCON `stop` + 60s grace before SIGTERM.
- JVM runs as a dedicated unprivileged user (UID 1000).
- RCON is bound to `127.0.0.1` on Paper, Purpur and Folia; Vanilla, Fabric and Forge cannot bind it to one address, so there it is on your LAN behind its auto-generated 32-character password (mode 0600). Never forward port 25575.
- Works offline: once a jar is cached, restarts don't need internet.
- The duplicate-plugin quarantine catches stale jars on boot before Paper complains.

---

## Ports

| Port | Direction | What |
|------|-----------|------|
| `25565/tcp + udp` | inbound | Minecraft Java Edition clients |
| `19132/udp` | inbound | Minecraft Bedrock / Geyser |
| `24454/udp` | inbound | Simple Voice Chat (optional plugin) |
| `8099/tcp` | inbound (LAN) | Ingress panel + hosted resource packs |
| `25575/tcp` | loopback (Paper, Purpur, Folia); LAN otherwise | RCON (panel + HA integration only; never forward it) |

The add-on uses `host_network: true` so Bedrock LAN discovery works.

---

## Where things live

```
/config/
├── minecraft           → symlink to the active world
├── minecraft-worlds/   ← each world's full server root
│   ├── default/
│   │   ├── world/                       Save files
│   │   ├── server.properties            Per-world gameplay settings
│   │   ├── plugins/                     Plugin jars
│   │   └── ops.json, whitelist.json, …
│   ├── creative/                        A second world; switch in the Worlds tab
│   └── …
├── minecraft-backups/  ← per-world backup history
│   ├── default/
│   │   ├── git/        Incremental git snapshots
│   │   └── archives/   tar.gz archives
│   └── …
├── resource-packs/     ← shared resource packs (served at /pack/<name>)
└── .bruh_minecraft/    ← HA integration IPC (sensors / services)

/data/
├── server-cache/       ← Cached server jars (keyed by version + build)
└── panel/              ← Panel state, RCON secret, logs
```

---

## Example configuration

The HA Configuration tab now holds only **install/container-level** options.
Gameplay settings (gamemode, difficulty, etc.) are per-world — edit them in
the panel's **Server Properties** tab.

```yaml
eula: true
active_world: default
server_type: paper          # paper | purpur | folia | vanilla | fabric | forge
minecraft_version: LATEST   # LATEST | SNAPSHOT | "1.21.4"
memory_mb: 4096
use_aikar_flags: true

auto_update_server: true
auto_backup: true
backup_interval_minutes: 60
backup_keep_count: 48
backup_use_git: true

enable_bedrock_support: true
geyser_auth_type: auto      # auto | floodgate | online | offline

plugins:
  - url: https://example.com/plugins/CustomThing.jar
install_essentialsx: true   # curated one-click installers
install_luckperms: true
install_coreprotect: true
```

Full option reference with rationale for every default: [`config.yaml`](config.yaml) (the comments are the docs) · [DOCS.md § Configuration reference](DOCS.md#1-configuration-reference).

---

## What's new in 1.14

- **Featured worlds.** One-click, fully server-side installs of big community worlds (starting with **Drehmal: APOTHEOSIS**) from the Worlds tab — staged as a switchable world, with the Java resource pack auto-converted for Bedrock/Geyser players.
- **New-world setup wizard.** Creating a world walks a multi-step wizard (name + seed → gameplay → rules → players & access → review) so every per-world setting is staged in one go.
- **Unified BRUH branding.** The add-on is now **BRUH Minecraft**, with the "Solid Blocks" icon, logo, and panel favicon from the BRUH Automation brand system.

See [CHANGELOG.md](CHANGELOG.md) for the full release-by-release history, including the 9-step first-run wizard, world import, resource-pack hosting, and performance hints from earlier releases.

---

## License & support

MIT — see [LICENSE](https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/LICENSE).

Issues and feature requests: <https://github.com/bruhautomation/BRUH-HA-Apps/issues>.

## Disclaimer

This is an independent project, **not affiliated with, endorsed by, or sponsored by Mojang or Microsoft**. "Minecraft" is a trademark of Mojang Synergies AB. Server software is downloaded from official upstream sources at runtime, and you must accept the [Minecraft EULA](https://www.minecraft.net/eula) yourself before the server will start.
