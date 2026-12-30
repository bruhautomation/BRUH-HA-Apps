# BRUH Minecraft — Documentation

Complete configuration reference, operational notes, and integration details.

---

## 0. Feature overview (what this add-on does)

A bird's-eye view so you can skim to the sections that matter to you:

- **Rock-solid Paper / Purpur / Folia / Vanilla / Fabric / Forge** server-jar management. `LATEST`, `SNAPSHOT`, or any pinned version; auto-resolves through PaperMC's `fill.papermc.io/v3` API (with v2 fallback), caches to `/data/server-cache`, re-downloads only when upstream changes.
- **Aikar-flagged Eclipse Temurin 25 JVM** with configurable memory, extra JVM args, and crash auto-restart (rate-limited so a fatal misconfig can't runaway-restart).
- **First-run wizard** in nine short steps: the EULA, server software, who joins (Java, Bedrock, with or without an account), the first world, players and access, performance, plugins, backups, and a review before the server starts. Only the EULA has to be answered; the rest has a sensible answer filled in.
- **Ingress panel** at the add-on's sidebar entry with:
  - Live dashboard — status dot, TPS health badge, *Tune for my hardware* recommender, players, latency.
  - Streaming console over SSE with INFO / WARN / ERROR colouring and a command input.
  - Players tab with one-click op / deop / kick / ban / pardon / whitelist, and what waits for a player's next join.
  - Per-world **Properties** tab (the `server.properties` keys, checked before they are saved).
  - **Add-ons** tab — one screen for everything in the world: plugins, data packs, server mods and resource packs (browser-added or not), whether each is working or waiting on a restart, a **Restart now** banner when one is owed, the server software and crossplay plugins with their versions and updates, and a Modrinth browser to add more.
  - Backups tab with every git snapshot and tar.gz archive and a **Restore** on each.
  - Worlds tab — switch / create / **import-from-zip** / delete, plus **Featured worlds** one-click server-side installs (e.g. **Drehmal: APOTHEOSIS**) playable on iPad/iPhone via Geyser with zero installs.
- **Bedrock cross-play** via Geyser (+ Floodgate when applicable). Auto-installed, auto-configured for your auth-type choice, and MTU / auth-type / validate-bedrock-login patched on every boot so iOS, Android, Switch, Xbox, PS and Windows 10/11 can connect.
- **Offline mode done right.** Set a world's `online-mode: false` (panel → **Properties**) and the add-on silently forces `enforce-secure-profile: false`, switches Geyser to `auth-type: offline`, uninstalls Floodgate, and sets `validate-bedrock-login: false` — the full chain of changes Microsoft / Mojang's and GeyserMC's defaults gate behind one flag.
- **Per-world settings.** Each world has its own `server.properties` — one world can be creative, another survival; switching loads each world's own gamemode, difficulty, world-gen, whitelist, etc.
- **World safety.** Incremental git-backed snapshots or tar.gz archive backups on a configurable schedule, with one-click restore from either format.
- **Home Assistant integration** — sensors (players, TPS, MOTD, difficulty, gamemode, …), binary sensors (online, RCON), buttons (Backup / Restart / Stop / Save), a notify entity that speaks in the game's chat, and the services (`rcon_command`, `say`, `give`, `teleport`, `set_gamemode`, `set_weather`, `set_time`, `get_status`, `backup_now`, lifecycle, player management, the add-on browser, and scripts written into the running world) that answer with the server's reply.
- **Add-on browser** — search Modrinth for plugins, data packs, server-side mods and resource packs this server can run and add them to a world in one press. They run on the server, so every player gets them — iPads and consoles through Geyser included — with nothing to install on a device.
- **brAIn** — with brAIn installed you can just ask: "teleport Emma to Dad", "make it day", "who's on?", "add a sit-anywhere plugin".
- **Self-healing.** Ghost-session auto-kicker clears stuck Bedrock handshakes; RCON client is thread-safe; bad plugin URLs log a warning instead of tanking startup; crash banner surfaces the last error lines on the dashboard.
- **Zero-dependency architecture.** Everything runs inside the one add-on container — no separate proxy jars, no VPS, no external broker.

> See [CHANGELOG.md](CHANGELOG.md) for the full version history.

---

## 0.1 Quick start

1. **Add the repository** in HA → **Settings → Add-ons → ⋮ → Repositories**:
   ```
   https://github.com/bruhautomation/BRUH-HA-Apps
   ```
2. Install **BRUH Minecraft** and click **Start**.
3. Open the sidebar **Minecraft** entry. The **welcome wizard** has nine steps: accept the EULA in the first, then keep or change what is filled in (Paper, the first world, plugins, backups). Click *Start the server* on the last — the add-on restarts and the panel takes over.
4. **Connect.** Java Edition → `<your-HA-host>:25565`. Bedrock → `<your-HA-host>:19132` (UDP; on the same LAN the server auto-appears in Minecraft's **Friends** tab).
5. **OP yourself.** Join once, then on the panel's **Players** tab click *op* next to your name. Ops persist in `ops.json` per world.

> The defaults are sensible for a home / family server. The rest of this document is reference reading.

---

## 0.2 Switchable server profiles (multi-world)

Since 1.3.0 the add-on can host multiple independent servers and flip between them with one option change. Each **world profile** is a full server root — its own world files, `server.properties`, plugins, and backup history — living at `/config/minecraft-worlds/<name>/`. Only one is active at a time.

Why you might want this:

- A creative-mode sandbox world for kids, plus a survival world for the adults, without any world-file mixing.
- Seasonal events (a "Halloween" profile, a "Summer vanilla" profile).
- A throwaway test server for trying new plugin combos without risking the main save.

How to switch:

- **Panel → Worlds tab** (recommended). Shows every world, its on-disk size, the active one, and a "Switch" button. Clicking Switch writes `active_world` and restarts the add-on so the new world loads — one click, no second step.
- **Add-on Configuration tab.** Set `active_world: <name>` and restart — same effect.
- **CLI**, for people with a shell inside the add-on's container: `/opt/bruh-mc/scripts/world-manager.sh list | create <name> [seed] | switch <name> | delete <name> | active`. `switch` sets `active_world`; restart the add-on after it.

World names are 1–32 characters, letters/digits/underscore/dash only.

### What's per-world vs shared (important!)

Since 1.8.0 **gameplay settings are per-world** — each world has its own `server.properties`, so one world can be creative and another survival. These things **travel with the world** — each has its own copy:

| Per-world | Notes |
|-----------|-------|
| `server.properties` — gamemode, difficulty, PVP, hardcore, whitelist, view/sim distance, world-gen (seed/type, packs, structures, mobs), online-mode, resource pack, command blocks, op level, connection throttle, idle timeout, MOTD, … | Edited on the panel's **Properties** tab. Seeded with sensible defaults the first time a world boots, then yours forever. |
| World save files (`world/`, `world_nether/`, `world_the_end/`) | The actual terrain & player data. |
| `plugins/` folder on disk | Jars live under each world's `plugins/`. |
| Backup history | `/config/minecraft-backups/<world>/` — the Backups tab only shows the active world's snapshots. |
| `ops.json`, `whitelist.json`, `banned-players.json` | Each world has its own op / whitelist / ban list. |

These are **install/container-level** and shared across every world (they're in the add-on's Configuration tab):

| Shared | Why |
|--------|-----|
| `memory_mb`, `use_aikar_flags`, `extra_jvm_args` | One JVM runs at a time, so heap/flags are process-level. |
| `server_type`, `minecraft_version` | One server jar is installed at a time. |
| `auto_update_server`, backups, `auto_restart_*` | Lifecycle policy for the add-on. |
| `enable_bedrock_support`, `geyser_*` | Geyser is installed once; "auto" auth reads the **active** world's online-mode. |
| `plugins:` list + `install_*` toggles | Jars get copied into the **active** world's `plugins/` on boot. |
| RCON password | Single secret per install, stored at `/data/panel/rcon.secret`. |
| `enable_ha_integration`, `announce_ha_events`, `auto_kick_ghost_sessions`, `auto_quarantine_duplicates`, `log_level` | Add-on-wide behaviour. |

**Implication:** want a peaceful creative world and a hard survival world? Easy now — set each world's difficulty/gamemode on the panel's Properties tab; they don't affect each other. Switching worlds loads that world's own settings.

### Switching — how it works (one click, since 1.2.9)

Panel → **Worlds** tab → click **Switch** on the profile you want. The panel:

1. Writes `active_world: <name>` into your add-on options via the Supervisor API.
2. Immediately triggers a full add-on restart (`POST /addons/self/restart`). The container goes down, `main()` in `run.sh` runs again on startup, `ensure_worlds_layout` re-points the `/config/minecraft` symlink at the new profile, and the server boots with that profile's world / plugins / ops.

The panel is unreachable for ~30 s while the container restarts — refresh after that. If the Supervisor refuses the restart call (rare; only if the add-on was granted reduced permissions), the panel surfaces the exact failure and you can click **Restart** on the HA add-on page manually.

**Why not use the header's Restart button?** That button only RCON-stops the JVM, which `run_server_loop` then relaunches inside the same container. `ensure_worlds_layout` does NOT re-run, so the symlink stays pointed at the old world. JVM-only restart is faster (~15 s vs ~30 s) and is the right tool for applying a change on the Properties tab that needs a restart, but it can't switch worlds.

The header's Restart also reads the add-on's options again, so the memory and JVM options, `auto_restart_on_crash` and the Bedrock options (`enable_bedrock_support`, `geyser_auth_type`, `geyser_mtu`) take effect with it. Every other option needs a restart of the add-on itself. A Geyser or Floodgate that could not be downloaded is fetched then too.

### Notes

- The legacy `/config/minecraft/` path is migrated to the `default` profile on first boot of 1.3.0, so existing installs keep their world unchanged.
- `delete` refuses to remove the currently-active profile. Switch away first.
- The world's save folder (`level-name` in `server.properties`) is not a setting on the Properties tab: another name there would start the server on an empty world. **Rename** on the Worlds tab renames the world.

---

## 0.25 Featured worlds (one-click, server-side — e.g. Drehmal)

Since 1.14.0 the **Worlds** tab has a **Featured worlds** section: curated
community worlds you can install with one click. Everything is hosted
**server-side**, which is the whole point — players (including **iPad / iPhone**
on Bedrock via Geyser) join and explore with **zero local installs**.

**What "Install" does** (runs in the background; the panel shows progress):

1. Downloads the complete world save — including its **bundled datapacks** —
   onto the server and stages it as a **new switchable world profile**. Your
   current world is untouched.
2. Writes that world's `server.properties` from the catalog recipe (gamemode,
   difficulty, command blocks, spawn protection, view distance, …).
3. Records a `.curated.json` marker so the next step knows what the world needs.
4. Downloads the world's resource pack, **hosts it for Java players**, and
   **auto-converts it to a Bedrock pack** dropped into that world's
   `plugins/Geyser-Spigot/packs/` folder.

**Then click Switch** (in the Worlds table). Switching to a featured world also:

- **Pins the server** to the software + Minecraft version the world requires
  (these are global options — one JVM runs at a time). Switching back to one of
  your own worlds in the panel puts the options back as they were; one you
  changed yourself in the meantime stays as you set it.
- **Enables Bedrock support** so the iPads/iPhones can join.
- Restarts the add-on so it boots the new world (~30 s).

### Drehmal: APOTHEOSIS

[Drehmal: APOTHEOSIS](https://www.drehmal.net) is a hand-built 12k × 12k
survival/adventure world (v2.2.2, **Minecraft 1.20.1**, **Paper**). The world
download is ~1.5 GB and comes from Google Drive, so the first install can take
several minutes and a chunk of disk.

**iPad / iPhone (Bedrock) reality check** — this is hosted entirely server-side
so the kids just join, but Bedrock has hard platform limits:

- ✅ **The world + its datapacks run on the server.** Bedrock clients join via
  Geyser and can explore the *entire* map with no install.
- ✅ **Textures are auto-pushed by Geyser.** The converter turns Drehmal's Java
  pack into a Bedrock pack Geyser sends on join — best-effort: vanilla block /
  item retextures come across; **custom 3D models, CustomModelData items, and
  animated textures don't convert** (a Bedrock limitation, not a bug).
- ❌ **Drehmal's optional Fabric mods cannot run on Bedrock at all** — there's no
  Java/Fabric on iPad/iPhone, and nothing server-side can change that. Per
  Drehmal's own docs these mods are **client-side only** (shaders, ambience,
  performance) and **aren't required to play**, so nothing gameplay-wise is lost.

For full visual fidelity you'd play on **Java** with Drehmal's official
installer (mods + pack) — but for family Bedrock play, the server-side install
gets everyone into the map with zero setup.

> **Tip:** if you have a hand-made or better Bedrock conversion of the pack,
> drop the `.mcpack` into `/config/minecraft-worlds/<world>/plugins/Geyser-Spigot/packs/`
> and Geyser will push it instead.

---

## 0.3 Panel access on mobile

The panel is served over HA's ingress, so anywhere the Home Assistant Companion app works (iOS, Android, web), the panel works too. 1.2.6 added a full mobile responsive layout:

- Tab row scrolls horizontally with momentum on iOS; the right edge fades out so you can tell there's more tabs to reach.
- Forms stack vertically on narrow viewports.
- Tables scroll horizontally inside their own container instead of breaking the layout.
- Input fields use 16px font to avoid iOS Safari's auto-zoom on focus.
- Touch targets honour the 40–44px minimum the iOS/Material design guides recommend.

If a page feels cramped, pull the companion app's **Sidebar → Minecraft** tile to full-width (there's no benefit to the "card" view here — the panel's own layout wants the pixels).

---

## 1. Configuration reference

The add-on's **Configuration** tab holds only **install/container-level** options (below). All are validated against the schema in `config.yaml`.

> **Where do gameplay settings live?** Not here. Gamemode, difficulty, PVP, world-gen, whitelist, view distance, resource pack, etc. are **per-world** — edit them on the panel's **Properties** tab and they're saved to that world's `server.properties` (see "Per-world settings" below).

### Required

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `eula` | bool | `false` | **You must set this to `true` to start the server.** Accepts the Minecraft EULA at <https://www.minecraft.net/eula>. |

### World selection

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `active_world` | `^[A-Za-z0-9_-]{1,32}$` | `default` | Which saved server profile is currently live. Each profile lives under `/config/minecraft-worlds/<name>/` with its own world, `server.properties`, plugins, and backups. See section 0.2 for the full multi-world workflow. |

### Server type & version

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `server_type` | `paper \| purpur \| folia \| vanilla \| fabric \| forge` | `paper` | Which distribution to run. |
| `minecraft_version` | `LATEST \| SNAPSHOT \| x.y[.z]` | `LATEST` | Game version. `LATEST` resolves to the newest stable release of the selected type for a **new** world; a world that already runs a version stays on it (and keeps getting newer builds of it) until you press **Upgrade this world** on the Add-ons tab, because an upgrade cannot be undone. |
| `auto_update_server` | bool | `true` | If `true`, re-resolve the jar on every add-on start. Disable to pin to the currently installed jar. |

Forge uses an installer and may need a few extra minutes on the first boot while it downloads its library tree.

### Per-world settings (panel → Properties)

These are **not** add-on options. Each world has its own `server.properties`; edit these on the panel's **Properties** tab and they save to the active world (so a creative world and a survival world keep their own values). The add-on seeds these defaults the first time a world boots, then never overwrites them. Difficulty, gamemode, and whitelist apply live over RCON; the rest take effect on the next restart.

| Key | Type / values | Default | Notes |
|-----|---------------|---------|-------|
| `motd` | string | `A BRUH Minecraft` | Server-list message. |
| `difficulty` | `peaceful \| easy \| normal \| hard` | `normal` | |
| `gamemode` | `survival \| creative \| adventure \| spectator` | `survival` | |
| `force-gamemode` | bool | `true` | Put every player back into `gamemode` on each join — the fix for "I set creative but it keeps loading survival". Set `false` to let players keep their last mode. |
| `max-players` | 1–1000 | `20` | |
| `view-distance` / `simulation-distance` | 3–32 | `10` | `simulation-distance` is the bigger performance lever. |
| `online-mode` | bool | `true` | Validate logins against Microsoft/Mojang. **Off** = cracked/offline play (kids without an Xbox account, LAN). |
| `enforce-secure-profile` | bool | `false` | Require Mojang-signed chat (MC 1.19+). Auto-forced `false` whenever `online-mode` is off. |
| `pvp` / `hardcore` / `allow-flight` | bool | `true` / `false` / `false` | `hardcore=true` forces survival. |
| `white-list` | bool | `false` | Only listed players may join (manage names in the Players tab). |
| `spawn-protection` | 0–10000 | `16` | |
| `level-seed` | string | `""` (random) | Only affects a freshly generated world. |
| `level-type` | `minecraft:normal \| :flat \| :large_biomes \| :amplified` | `minecraft:normal` | |
| `initial-enabled-packs` / `initial-disabled-packs` | comma list | `vanilla` / `""` | Experimental feature packs (keep `vanilla`). See note below. |
| `allow-nether` / `generate-structures` | bool | `true` | |
| `spawn-monsters` / `spawn-animals` / `spawn-npcs` | bool | `true` | |
| `prevent-proxy-connections` / `hide-online-players` | bool | `false` | |
| `resource-pack` / `resource-pack-sha1` / `require-resource-pack` | URL / string / bool | `""` / `""` / `false` | |
| `max-world-size` | 1–29999984 | `29999984` | |
| `network-compression-threshold` | -1–65536 | `256` | |
| `entity-broadcast-range-percentage` | 10–1000 | `100` | |
| `enable-command-block` | bool | `false` | Needed for command blocks / many adventure maps. |
| `op-permission-level` | 1–4 | `4` | Power level granted to OPs. |
| `connection-throttle` | 0–60000 | `4000` | Per-IP connection gap (ms). `0` avoids the "Slow down!" kick on rapid iOS retries. |
| `player-idle-timeout` | 0–1440 | `0` | Auto-kick after N idle minutes. `0` disables. |

> **OP a player:** join once, then click **op** on the Players tab (ops persist per-world in `ops.json`). For creative building, set `gamemode=creative` (and `enable-command-block=true` if you want command blocks) on that world.

> **Enabling experiments:** Mojang gates experimental content — and the newest experimental game rules — behind named *feature packs*. Add them to `initial-enabled-packs` (comma-separated, keep `vanilla`). Recent examples on 1.21.x: `minecart_improvements`, `redstone_experiments`, `trade_rebalance`. Experiments are baked in at world **creation**, so this only affects **newly generated** worlds — create a fresh world from the **Worlds** tab with the pack enabled.

#### "Please log into Xbox to join this server" / "You are not permitted to join…"

If you — or your kids — want to play **without an Xbox/Microsoft sign-in** on either Java **or** Bedrock:

1. Set `online-mode` to **Off** on the world (panel → **Properties**).
2. Leave `enforce-secure-profile: false` (the default; auto-forced off whenever `online-mode` is `false`).
3. Leave `geyser_auth_type: auto` (add-on option; resolves to `offline` automatically when the active world's `online-mode` is `false`).
4. Restart. Any Java username now connects, and Bedrock clients join under whatever username is set on their device — **no Xbox sign-in required**.

Two important subtleties with Geyser:

- `geyser_auth_type: floodgate` **still requires the Bedrock client to be signed in to Xbox Live** (Floodgate uses the XUID to identify the player). It's the right default for public-facing servers, but it's not "no login needed."
- `geyser_auth_type: offline` removes the Xbox requirement entirely. Bedrock usernames are taken verbatim from the player's device, and Floodgate's `.`-prefix no longer applies. This is the correct setting for LAN-only / family servers. Two things the add-on does under the hood for this mode:
    1. **Uninstalls Floodgate** (Geyser delegates auth to it whenever the jar is present, and Floodgate requires a valid Xbox XUID).
    2. **Sets `advanced.bedrock.validate-bedrock-login: false`** in Geyser's config — this is the toggle that actually suppresses Geyser's pre-auth signed-chain check. Without it, Geyser kicks every Bedrock client whose login JWT isn't signed by Mojang's Xbox Live root key, which includes every LAN-only device and every client that isn't currently signed in to Xbox.

Offline mode is **not safe for public/internet-exposed servers** — anyone can spoof any username. Use it only on LAN or when you fully trust the player pool.

#### Cheats / creative commands

To use the "cheat" commands (`/gamemode`, `/give`, `/tp`, `/summon`, `/fill`, …):

1. Set that world's `gamemode` (or just OP yourself — OPs can always run them). On the panel's Properties tab, set `enable-command-block` to **On** if you want command blocks.
2. Join once, then click **op** next to your name on the panel's **Players** tab. Ops persist per-world in `ops.json`.

### JVM / performance

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `memory_mb` | 512–65536 | `2048` | Applied as both `-Xms` and `-Xmx` (recommended for steady GC behaviour). |
| `use_aikar_flags` | bool | `true` | Use the widely-recommended Aikar G1GC tuning for Minecraft. |
| `extra_jvm_args` | string | `""` | Append-your-own extra JVM flags. |

### RCON

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `rcon_password` | password | `""` (auto-generated) | Pre-set the RCON password instead of letting the add-on generate one. Leave blank and a random 32-character password is written to `/data/panel/rcon.secret` (mode `0600`) on first boot. |

RCON is always enabled on port `25575`. On **Paper, Purpur and Folia** it is bound to `127.0.0.1` (the add-on sets Paper's `rcon.ip` key), so only the HA host can reach it. **Vanilla, Fabric and Forge have no setting to bind RCON to one address**, and because the add-on runs with `host_network: true`, RCON on those server types listens on every interface of the HA host and is reachable from your LAN. There it is protected only by its password: the generated one is 32 random letters and digits (about 190 bits), which cannot be guessed, but RCON sends it unencrypted, so **never forward port 25575 on your router**, and if you set `rcon_password` yourself, make it as long and random. Only the ingress panel and the HA bridge use the password. You almost never need to set `rcon_password` yourself; the auto-generated one is what you want.

### Backups

| Option | Type | Default |
|--------|------|---------|
| `auto_backup` | bool | `true` |
| `backup_interval_minutes` | 5–1440 | `60` |
| `backup_keep_count` | 1–500 | `48` |
| `backup_use_git` | bool | `true` |

Two modes:

- **git** — worlds are rsynced into a git repo at `/config/minecraft-backups/<world>/git/` and committed with a timestamped message. Always kept: the newest `backup_keep_count` snapshots, all of the last two days, and every one you made yourself with the **Backup** button. One made before a restore, a world change or a companion change is kept for 90 days. Of the rest, the last one of each day is kept for 30 days, and after that the last one of each week. Pruning works on whatever branch the repository uses, moves the branch only after checking the newest snapshot is unchanged, and leaves the history as it was before at `refs/bruh-minecraft/before-prune` until the next backup. Each time it drops more than 48 snapshots at once, as the first time after an update can, the whole history also stays under `refs/bruh-minecraft/before-big-prune/` for a week, and its disk space comes back after that. Inside the add-on's container, `/opt/bruh-mc/scripts/prune_snapshots.py --repo /config/minecraft-backups/<world>/git --keep 48 --dry-run` lists what would be kept and dropped without changing anything. The disk space of dropped snapshots comes back over the following days: once a day, after a scheduled backup, what no snapshot uses any more is removed, and once a week the history is packed, so a region file that changed a little takes only the change. Packing needs as much free disk space as the history itself takes, stops as soon as the next backup is due or you ask for a restore, and writes the size before and after to `/data/panel/backup.log`.
- **tar.gz archives** — timestamped gzip tarballs are written to `/config/minecraft-backups/<world>/archives/`, and the oldest past `backup_keep_count` are removed (never one made before a restore).

Either way a backup holds the world and, beside it, the settings of its plugins and mods (their text files), its scripts with the list of them, and what the panel keeps about the world: the companion's characters, the build log, named places and the journal. Not in it: the plugins and mods themselves, their databases, any file over 5 MB, anything a plugin has collected that comes to more than 20 MB, and the settings the add-on writes itself (Geyser's `config.yml`, Paper's `paper-global.yml`). A backup made before the add-on did this holds only the world, and its row says so.

You can trigger a one-shot backup at any time:

- Panel → **Backup** button in the header.
- HA service call: `bruh_minecraft.backup_now`. A backup made this way is thinned out like a scheduled one.

### Auto-restart

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `auto_restart_on_crash` | bool | `true` | Re-launch the JVM automatically when it exits unexpectedly. |
| `auto_restart_schedule` | cron expression | `""` | Optional scheduled restart (for long-running servers with memory creep). Five fields, minute hour day-of-month month day-of-week, in Home Assistant's time zone: `"0 4 * * *"` restarts at 4 AM every day, `"30 5 * * 1"` at 5:30 AM on Mondays. A plain time such as `"04:00"` also means every day at that time. Blank disables. The first-run wizard's *Nightly restart at 4 AM* sets `"0 4 * * *"`. |

Crash restarts back off — 10 s, 30 s, 1 min, 2 min, then 5 min between attempts — and are capped at 10 in a rolling hour; the 11th crash within an hour makes the add-on give up, log why, and stop. Fix the cause, then start the add-on again.

A scheduled restart is the panel's **Restart**: players see "Server restarting in 1 minute" and "…in 10 seconds" in chat, then the world is saved and the server stops and comes straight back. If the server is not running at that time the restart is skipped. Its log is `/data/panel/restart-scheduler.log`. The panel's **Restart**, the `bruh_minecraft.restart_server` service and a scheduled restart relaunch the server even with `auto_restart_on_crash` off: that option only decides what happens after a crash.

The **Stop** button in the panel (and the `bruh_minecraft.stop_server` service) saves the world and stops the server, and **the add-on stops with it**: the panel closes and the HA sensors go unavailable. Start the add-on again (Settings › Add-ons › BRUH Minecraft › **Start**) to bring the server back.

### Connection handling

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `auto_kick_ghost_sessions` | bool | `true` | When Paper rejects a new login with "You are already connected to this server!" (because a previous connection hung), a background daemon tails the server log and RCON-kicks the stale session so the retry succeeds. No plugin needed. Leave on unless you're debugging a custom auth plugin. |

The related per-IP **connection throttle** and **idle timeout** are per-world settings (`connection-throttle`, `player-idle-timeout`) on the panel's **Properties** tab. Drop `connection-throttle` to `0` (LAN-safe) to avoid the "Slow down, you're connecting too fast!" kick on rapid iOS retries.

### Plugins (Paper / Purpur / Folia)

Each entry has a `url`, and a `name` when the jar should be saved under another name than the one the address ends in:

```yaml
plugins:
  - url: https://example.com/Essentials-2.21.2.jar
    name: Essentials.jar           # optional: the file name in plugins/
  - url: https://example.com/ViaVersion.jar
```

A `name` has letters, digits, dots, dashes and underscores; with anything else in it, the name from the address is used and the log says so. Home Assistant refuses a plain address without `url:`. Only `paper`, `purpur`, and `folia` load Bukkit plugins; for `fabric`/`forge` the `plugins:` list is ignored (mods go in `/config/minecraft/mods/` instead). Plugins are fetched with `If-Modified-Since`, so restarts don't re-download unchanged files.

**URL gotchas to save you a debug cycle:**

- `releases/latest/download/X.jar` only resolves when the asset is literally named `X.jar`. Many projects version their filenames (`NickNamer-5.15.0.jar`), which 404s the `/latest/download/` URL — pin the exact version in that case (`releases/download/5.15.0/NickNamer-5.15.0.jar`).
- GitHub anonymous rate limits occasionally serve an HTML page instead of a jar. The add-on rejects downloads that don't start with `PK` and logs `download isn't a valid jar` — just restart the add-on a few minutes later.
- Per-plugin failures are isolated since 1.2.5; a single bad URL can't prevent the server from starting (the failing plugin is skipped with a warning).

**One-click plugins.** A switch per popular plugin. One that is on is fetched from Modrinth at every start of the add-on: the newest build for your server's Minecraft version (a release build when there is one), or skipped with a warning when there is none. A plugin another one needs comes with it. Switching one off does **not** remove the jar: remove it on the panel's **Add-ons** tab. Their commands are in [PLUGINS.md](PLUGINS.md).

| Option | Default | What it does |
|--------|---------|--------------|
| `install_viaversion` | `true` | ViaVersion: newer clients can join |
| `install_viabackwards` | `true` | ViaBackwards: older clients can join. Brings ViaVersion |
| `install_essentialsx` | `false` | EssentialsX: homes, `/tpa`, warps, kits, `/heal` |
| `install_essentialsx_chat` | `false` | EssentialsX Chat: chat formatting and group prefixes. Brings EssentialsX |
| `install_luckperms` | `false` | LuckPerms: permissions and groups |
| `install_worldedit` | `false` | WorldEdit: change many blocks at once, for builders |
| `install_coreprotect` | `false` | CoreProtect: who placed or broke what, and rollback |
| `install_griefprevention` | `false` | GriefPrevention: land claims with a golden shovel |
| `install_chestsort` | `false` | ChestSort: sorted chests and inventories |
| `install_veinminer` | `false` | VeinMiner: break one ore to mine the whole vein |
| `install_mcmmo` | `false` | Nothing: mcMMO is not on Modrinth. Put the address of its jar in `plugins:` |
| `install_spark` | `false` | Nothing: Paper and Purpur have spark built in from Minecraft 1.21 on. Run `/spark` |

**Two copies of one plugin.** With `auto_quarantine_duplicates` (default `true`) the add-on looks through the active world's `plugins/` at every start and moves aside every jar that would stop another one: all but the newest copy of a plugin, and a jar built for a newer Minecraft than the server runs. They go to `plugins/.quarantine/`, with the reason in `QUARANTINE.md` there; nothing is deleted. To use one after all, move it back into `plugins/`, take the other copy out, and restart. With the option off, Paper logs "Ambiguous plugin name" and leaves out one of the two.

### Settings precedence — who wins when you change a thing

Two clean, separate sources of truth (since 1.8.0):

1. **Gameplay/world settings → the active world's `server.properties`.** Edit them on the panel's **Properties** tab. On boot the add-on only enforces infra keys (RCON/query/ports) and **seeds defaults the first time**; after that it never overwrites your values, so panel edits persist and stay per-world. Difficulty/gamemode/whitelist apply live over RCON; the rest take effect on the next restart. (`enforce-whitelist` is derived from `white-list`, and `enforce-secure-profile` is forced off in offline mode — both managed for you.)
2. **Install/container settings → the add-on Configuration tab.** EULA, RAM, server type/version, backups, Bedrock, plugins, etc. These are global (one JVM, one jar).
3. **Plugin list (`plugins:`) vs the panel's Add-ons tab.** The add-on downloads every URL in `plugins:` on boot (with `If-Modified-Since`, so it's cheap). Deleting a plugin from the panel removes the jar from disk, but if the URL is still in `plugins:`, it comes back on next restart. Want it gone? Remove the entry from `plugins:` AND delete the jar.
4. **Ops/whitelist/bans** are per-world JSON files; the Players tab edits them and they persist.

**Rule of thumb:** anything about *how this world plays* → Properties tab. Anything about *how the add-on runs* → Configuration tab.

### HA integration

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enable_ha_integration` | bool | `true` | Deploy the `bruh_minecraft` custom integration and start the file-IPC bridge. |
| `announce_ha_events` | bool | `true` | Let Home Assistant post in the game's chat through the `bruh_minecraft.say` service and the Broadcast notify entity (e.g. "front door opened"). Off, both are refused with an error saying so; the sensors and every other service keep working. |

### Bedrock cross-play (iOS / Android / consoles)

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enable_bedrock_support` | bool | `true` | Auto-install Geyser + Floodgate so Bedrock clients can connect. |
| `geyser_auth_type` | `auto \| floodgate \| online \| offline` | `auto` | Controls Geyser's Bedrock authentication. `auto` picks `offline` whenever the active world's `online-mode` is `false` (no Xbox sign-in required on Bedrock either) and `floodgate` otherwise. Set explicitly to override. |
| `geyser_mtu` | 576–1492 | `1400` | Geyser's Bedrock UDP MTU. Drop to `1200` if iOS clients hang on **"Connecting multiplayer server…"** — many home Wi-Fi routers fragment UDP packets above ~1200 bytes mid-handshake, which Bedrock doesn't recover from gracefully. |

With this enabled (the default) the add-on brings Geyser and Floodgate up to date on every boot, on Paper, Purpur and Folia from GeyserMC's v2 API:

- **Geyser** bridges the Bedrock protocol (UDP:19132) to your Java server.
- **Floodgate** lets Bedrock players log in without needing a Java / Mojang / Microsoft account linked to Minecraft Java Edition.

Bedrock clients connect to `your-home-assistant-host` on port `19132` (UDP) — the same port the add-on already exposes. Cross-play works for Paper / Purpur / Folia. **Fabric** gets Geyser, Floodgate and the Fabric API they need as mods, from Modrinth, in the build for the world's Minecraft version. A new Minecraft version often comes out before Geyser is ready for it on Fabric; the server then starts without Bedrock players, the log and the Add-ons tab say so, and Geyser is looked for again every time the server or the add-on restarts. Vanilla and Forge aren't supported by Geyser-as-a-plugin; you'd need to run Geyser-Standalone separately and should set `enable_bedrock_support: false` to avoid the warning log.

**LAN auto-discovery:** Because this add-on runs with `host_network: true`, the server appears automatically in Minecraft's **Friends** tab on any phone/tablet/console on the same LAN. If it doesn't show up:

- Make sure the device is on the **same subnet/VLAN** as your Home Assistant host. Guest networks, "IoT VLANs," and client isolation block UDP multicast.
- Manual fallback: **Servers** tab → **Add Server** → enter `<HA host IPv4>` and port `19132`.
- `homeassistant.local` sometimes fails on iOS — always prefer the raw IPv4 address.

Geyser + Floodgate files land in `/config/minecraft/plugins/` (or `mods/` for Fabric) and are shown under **Server software** on the Add-ons tab with their versions. They are not removable from the panel: turn `enable_bedrock_support` off and restart, which removes the files the add-on put there and leaves a Geyser you installed yourself. They download their newest build every time the add-on starts (**Update everything now** does that on demand).

When the download site does not answer, the files that are there stay as they are and Bedrock players can still join; the row says that the last check failed. When there is no copy yet, the row says **Not installed**, tablets, phones and consoles cannot join, and it is tried again every time the server or the add-on restarts. A site that never answers holds a start up for about a minute per file.

### Diagnostics

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `log_level` | `trace \| debug \| info \| notice \| warning \| error \| fatal` | `info` | Verbosity of the add-on's own startup / lifecycle logging (the orange text in the add-on **Log** tab). Has no effect on Minecraft server log output, which is controlled by `logback.xml` inside the server jar. Bump to `debug` or `trace` when filing a bug report. |

---

## 2. Ingress panel tour

The panel is reachable from the **Minecraft** entry in HA's sidebar (or directly via the add-on's ingress link).

### Dashboard

- Real-time status dot, version, uptime and memory: first what the server holds on this machine (Java takes about its whole allowance when it starts), then how much of that allowance the game uses, which is known on Paper and Purpur.
- **Performance** card with TPS (1m/5m/15m) and latency, plus a colored *healthy / degraded / struggling* badge driven by the 5-minute TPS (green ≥ 19.5, yellow ≥ 17, red below). While more memory is set than fits this machine, a server that keeps up reads *smooth · memory set too high* in yellow instead of *healthy*.
- **Tune for my hardware** button (1.9.0+): looks at the machine's memory as it is now (what is free, what the server holds, what was moved out to swap) and its CPU, and proposes `memory_mb` (global), plus per-world `view-distance` / `simulation-distance`. Click → confirm with rationale → applies. Memory writes back to the add-on Configuration via the Supervisor; distances write to the active world's `server.properties`. Both take effect on the next restart. When the memory set in Configuration is more than fits, the card says so, and it looks again every few minutes.
- Current player list with pill badges.
- Quick-chat (`/say`) and one-shot RCON command bar.

### Console

- Streams the live JVM log via SSE (`/api/logs/tail`).
- Colour-coded INFO / WARN / ERROR lines.
- Command input at the top — type a command (no leading slash) and press enter.
- Auto-scroll toggle and clear-buffer button.

### Players

- Everyone who has joined or is on the whitelist, with who is on now. Each row has **Make operator** and, while the whitelist is on, its whitelist button; **Kick** and **Ban** are under **More**.
- The whitelist's own switch at the top. While it is off, it names everyone who has played here and is not on the list, and its button adds them before it turns the whitelist on. **Turn on without them** leaves them off. If a name cannot be added, the whitelist stays off and the panel says which.
- **Add or manage by name** for a name that is not in the list, including `Pardon`. A Bedrock player's name starts with a dot.

### Properties

- Shows the active world's `server.properties` keys.
- A key with a box (MOTD, difficulty, gamemode, PVP, whitelist, world-gen, …) is written to **this world's** `server.properties` — the per-world source of truth, so the change persists and is scoped to this world. Difficulty/gamemode/whitelist apply live via RCON; the rest take effect on the next restart.
- A yes/no key is **On** or **Off**, and game mode, difficulty and world type are named as on the Worlds tab. The file keeps Minecraft's own values (`true`, `creative`). A value the list does not know is shown as it is written in the file, and stays until you choose another.
- Infra keys (RCON/query/ports) are read-only — the add-on manages them.
- The world's name is shown at the top. It is changed with **Rename** on the Worlds tab.

### Add-ons

One screen for everything added to the active world. The closest a Java
server gets to Realms add-ons, and for a house full of iPads arguably better:
a Realms "add-on" is a Bedrock *behavior pack*, which a Java server cannot
run; what it can run is anything that lives on the **server**, and that
reaches every player whatever they play on, because Geyser translates the
result and nothing is installed on the device.

**In this world.** Every plugin, data pack, server mod and resource pack the
world has — added from the browser, by hand, by link or by the `plugins:`
option — grouped by kind, each saying where it stands:

- **Enabled** — loaded now.
- **Restart the server to turn it on** — added since the server started.
  Plugins, mods and a resource-pack change need a restart; data packs do not
  (the panel reloads them live).
- **Turns on when the server starts** — the server is stopped.
- **Not in use** — a resource pack in the library that this world does not
  offer; **Use in this world** switches to it.
- **Turned off** — by its switch here, or a data pack turned off in the game
  with `/datapack disable`; **Turn on** brings either back.

A plugin whose data takes 100 MB or more says how much, and one that has
complained in the server's log since the last start shows its first line, with
the others folded under it. When the complaint is that it is the wrong build
for your server and Modrinth has the right one, the row says so with a button
to use that build. When it is that records could not be saved, the row says
that some may be missing, and names another plugin for the job where the
add-on knows one. Two
plugins that do the same job are named together, with what that costs, or with
which of them failed to save its records since the last start: that is the one
to turn off.

When Modrinth has a newer version of something added from the browser, its row
says so. The card above the list names each one with its old and new version,
says whether the server needs a restart, and its **Update** gets them all. A row that says *Same
version, Paper build available* has nothing newer, only a build made for your
server: **Use the Paper build** under its **…** puts it in.

What BRUH Minecraft puts in the world itself, BRUH Sight on Paper and Purpur
and the companion's spyglass data pack, is listed as made by BRUH Minecraft.
The add-on puts them back itself, so those rows have no **Turn off** or
**Remove**.

What BRUH Minecraft puts in the world itself, BRUH Sight on Paper and Purpur
and the companion's spyglass data pack, is listed as made by BRUH Minecraft.
The add-on puts them back itself, so those rows have no **Turn off** or
**Remove**.

When anything is waiting, a banner at the top says exactly what (*Added
VeinMiner, removed Chairs*) with a **Restart now** button. Removing something
another add-on needs asks first, and so does removing a resource pack another
world offers: all worlds share one folder of packs.

**Server software.** The server (Paper, Purpur, …) with its Minecraft version
and build, and the crossplay plugins under it — Geyser, Floodgate,
ViaVersion, ViaBackwards — with their versions. The add-on looks for a newer
build of those every time it starts, and each row says when it last looked and
what came of it; **Update everything now** restarts the add-on to do it on
demand. When a newer Minecraft version is out, **Upgrade
this world** takes a backup and moves the world to it. A world is never
moved to a new Minecraft version on its own: the upgrade rewrites the world
for the new version and cannot be undone, and a plugin built only for the
old version may stop loading.

**Add more.** One search across plugins, data packs, server mods and
resource packs (or narrow it to one), filtered to what this server can
run. **Select** several and press **Add all to world** to add them in one
go. Under it, **Add your own file or link** takes a plugin URL or a
resource-pack `.zip` (≤ 250 MB, served to players at
`http://<your-HA-host>:8099/pack/<filename>` on the LAN).

- **Plugins** (Paper / Purpur / Folia) and **data packs** — every Java and
  Bedrock player gets them.
- **Server mods** (Fabric / Forge) — only the ones Modrinth marks as needing
  nothing on the client, because a mod every client must also have is a mod an
  iPad can never join with.
- **Resource packs** — Java players are offered the pack when they join;
  Bedrock players are pushed a converted copy by Geyser. The conversion is
  best-effort: flat block and item textures convert, custom 3D models and
  sounds do not.

Anything an add-on requires is installed with it, the resource pack a data
pack needs included; when the world already offers another pack, the message
says where to switch. Downloads come only from
Modrinth's CDN and must match the SHA-512 Modrinth published. Add-ons are per
world (`.bruh-addons.json` in the world folder), like everything else in
`plugins/`.

### Backups

- One row per backup with its time, tagged when it was **Manual**, **Before a world change**, **Before a companion change** (a large change the companion made), **Before a restore**, or during or beside play. Quiet scheduled ones fold into one row per day.
- Archives (`backup_use_git: false`) with their time and size.
- One-click **Restore** on any row — the world as it is now is backed up first (nothing is restored if that backup fails), then the server is stopped, the world is put back exactly as it was at that time with its plugin settings, scripts, characters and build log, and the add-on restarts the JVM automatically. What came later goes, a Nether first visited since included; a backup from before a rename goes into the world under its present name. The backup is unpacked first, so a restore needs free disk space for a second copy of the world, and a backup that cannot be read or a server that does not stop leaves the world as it is and says so. Each snapshot row shows its time, the world's size and who was online, where the snapshot recorded them.
- Backups shown are scoped to the **currently-active world profile**. Switch worlds from the Worlds tab to browse another profile's history.

### Worlds

- Lists every world profile under `/config/minecraft-worlds/` with on-disk size and an "Active?" marker.
- **Switch** sets `active_world` and restarts the add-on so the chosen world boots — one click, no second step.
- **Create** stages an empty profile (optional fixed seed); name must be 1–32 characters, `[A-Za-z0-9_-]`.
- **Import** (1.10.0+) accepts a Minecraft world `.zip` (up to 2 GB). The add-on finds the directory containing `level.dat` automatically (works whether it's at the root of the zip, one level deep, or in a re-zipped backup) and stages it as a new switchable world, with the `<world>_nether` and `<world>_the_end` folders beside it and the gameplay settings of the `server.properties` beside it. Then *Switch* into it. A zip with several worlds and nothing to say which one is refused. If a proxy in front of Home Assistant limits upload size, use Home Assistant's own address on your network.
- **Download** saves a world as a `.zip` that Import takes back: the world, its nether and its end, and `server.properties` without the RCON password and the other keys that belong to this server. Plugins, players' whitelist and backups are not in it.
- **Delete** removes both the world directory and its backup history; refuses to delete the active profile (switch away first).

---

## 3. Home Assistant integration

The add-on deploys a companion integration to `/config/custom_components/bruh_minecraft/`. Home Assistant auto-discovers it via the Supervisor (`discovery: - bruh_minecraft` in `config.yaml`).

### Device & entities

All entities live under a single device, **BRUH Minecraft Server**, so an entity id is its platform, `bruh_minecraft_server_` and the name below: `sensor.bruh_minecraft_server_players_online`.

| Platform | Name | Notes |
|----------|-----|-------|
| sensor | `players_online` | with `players` list in attributes |
| sensor | `max_players` | |
| sensor | `tps_1m` / `tps_5m` / `tps_15m` | Paper, Purpur and Folia only (reads `/tps`) |
| sensor | `latency` | status ping latency, in ms |
| sensor | `started` | when the server started, a timestamp Home Assistant shows as "3 hours ago"; it changes only at a restart, and is empty while the server is off |
| sensor | `uptime` | seconds since the server started; empty while it is off. A new value at every poll, so it is switched off on a new install (an install that already had it keeps it); `started` says the same once per restart |
| sensor | `version` | with server-brand string in attributes |
| sensor | `server_type` / `motd` / `difficulty` / `default_gamemode` | |
| binary_sensor | `online` | Minecraft status ping succeeds |
| binary_sensor | `rcon_reachable` | RCON handshake succeeds (disabled by default) |
| button | `backup_world`, `restart_server`, `stop_server`, `save_world` | |
| notify | `broadcast` | says a `message` in the game's chat, with an optional `title` above it, through `notify.send_message`; needs `announce_ha_events`, and fails with the reason while the server is off. Without a title it is one line of at most 256 characters |
| sensor | `world_time` | sunrise / day / sunset / night; `hour`, `clock`, `day` in attributes. When it cannot be read it keeps the last value, and `problem` says why (`time.note` in `get_world`) |
| sensor | `world_day` | the world's day count |
| sensor | `world_weather` | clear / rain / thunder (`source`: the server, or the last save); it keeps the last value when neither says |
| sensor | `world_feed` | the latest thing that happened; the last 15 events and who was last seen in attributes |
| sensor | `last_save` / `last_backup` | timestamps |
| sensor | `building` | what is being built now, or `idle`; progress, the part of the build and recent builds in attributes |
| sensor | `companion` | `off` when no companion runs, else `idle`, `acting` or `asking`; its name, the open question and the last action in attributes |

`sensor.bruh_minecraft_server_players_online` also carries `details`: each player's dimension, position,
the place they are near, game mode, health and food. Whoever is on, and
everything above, goes to unknown/off when the add-on has not written for
three minutes, so a stopped add-on never reads as a world with people in it.

### Services

| Service | Fields |
|---------|--------|
| `bruh_minecraft.rcon_command` | `command` |
| `bruh_minecraft.say` | `message` |
| `bruh_minecraft.give` | `player`, `item`, optional `amount`, `next_join` |
| `bruh_minecraft.set_weather` | `weather` (clear/rain/thunder) |
| `bruh_minecraft.set_time` | `time` (day/night/noon/midnight or ticks) |
| `bruh_minecraft.backup_now` | — |
| `bruh_minecraft.restart_server` | — |
| `bruh_minecraft.stop_server` | — |
| `bruh_minecraft.op_player` / `deop_player` / `kick_player` / `ban_player` / `pardon_player` / `whitelist_add` / `whitelist_remove` | `player` |
| `bruh_minecraft.teleport` | `player`, then `to_player` **or** `x`, `y`, `z` (numbers or `~`-relative) |
| `bruh_minecraft.set_gamemode` | `player`, `gamemode` (survival/creative/adventure/spectator), optional `next_join` |
| `bruh_minecraft.get_status` | — (response only: who is online now, plus the last stats) |
| `bruh_minecraft.list_addons` | — (response only: what the browser can offer and what the world has) |
| `bruh_minecraft.search_addons` | `query`, optional `kind`, `offset` to go on where a page of results ended (response only) |
| `bruh_minecraft.install_addon` | `id`, `kind` from a search |
| `bruh_minecraft.remove_addon` | `id` |
| `bruh_minecraft.get_world` | — (response only: players and where they are, time, weather, the feed, saves, builds) |
| `bruh_minecraft.list_builds` | optional `status`, `limit` (response only) |
| `bruh_minecraft.save_build` | `title` to add a job, or `id` to change one; `part`, `status`, `progress`, `bounds`, `notes`, `image`, `by` |
| `bruh_minecraft.delete_build` | `id` |
| `bruh_minecraft.rename_world` | `name` (as said; the folder takes a safe form of it) |
| `bruh_minecraft.set_skin` | `player`, `skin` (a Java Edition player's name, an https link to a skin picture such as a PNG, or `clear`), optional `next_join`: through SkinsRestorer, answering whether it went on |
| `bruh_minecraft.list_scripts` | — (response only: the scripts written through `write_script`, and whether Skript is installed) |
| `bruh_minecraft.write_script` | `kind` (`skript` or `datapack_function`), `name`, `content`, optional `by` |
| `bruh_minecraft.remove_script` | `kind`, `name` |
| companion services | see **The companion contract** below |

A player may be a name or `@a` (everyone), `@p`, `@r`. Every service that has
something to say returns the server's reply as response data (`response_variable`
in a script), and a refusal — or an add-on that did not answer — fails the call
with the reason, so it shows in the automation trace.

**Wait until they join.** `give`, `set_gamemode`, `set_skin` and
`companion_say` take `next_join: true`. For a player who is not playing, the
add-on then keeps the change and answers with what is `waiting` and a `note`,
instead of failing; a few seconds after they next join it is done once, and the
world's feed says so. If they are playing it is done at once, as without the
field. The Players tab lists what waits, with a **Cancel** on each. A change is
dropped after 30 days, and one the server refuses is tried at three joins, with
its reason shown. A newer game mode or skin replaces the one waiting for the
same player. What waits belongs to the world it was asked in and is kept over a
restart (`.bruh-world/next_join.json`; a backup leaves it out, so a restore
gives nothing twice). Nothing else can wait: no command, and nothing about operators, the
whitelist or bans.

**Plugins that answer the console.** Many plugins (SkinsRestorer's `skin set`
and `sr status`, Skript) send their message to the server console instead of
back over RCON. When RCON's reply is empty, `rcon_command` (and the panel's
console box) answers with the console lines the server wrote in the second
after the command instead, so a plugin's success or error comes back as the
reply. SkinsRestorer answers a skin only after fetching it, seconds later, so
`set_skin` — and a `skin set`/`skin clear` through `rcon_command` — waits up
to 30 seconds for its last word (or for its record of the player to change)
and answers with it; a failure fails the call with SkinsRestorer's reason.

A command that neither RCON nor the console answers comes back with an empty
reply, `silent: true` and a note that the server said nothing about it.

**A check is not chat.** `execute if block … run say ok` puts "[Rcon] ok" in
every player's chat. `rcon_command` sends a check that ends in `run say` and
one word without the say, so it answers "Test passed" or "Test failed" to
the caller alone.

**Scripts in the running world.** `write_script` puts a Skript script into
`plugins/Skript/scripts/<name>.sk` (only when the Skript plugin is installed)
or a function into the world's `bruh_scripts` data pack (run it with
`function bruh_scripts:<name>`), then reloads just that, with no restart. If
it does not load, the call fails with Skript's or the data pack loader's
errors; the file stays so the next write can fix it. A name is 1 to 48
lowercase letters, digits, `_` and `-`, and a script is at most 64 KB. What
was written is recorded per world in `.bruh-scripts.json`, and only those
scripts can be overwritten or removed: a script of the same name that was put
there some other way is left alone.

All services are routed through a file-based IPC bridge at `/config/.bruh_minecraft/`. HA Core drops a JSON request; the add-on watches that folder, handles the request via RCON, and writes a response file back.

### What is going on in the world

The panel watches the world while the server runs: who is on and where
(from BRUH Sight every second on Paper and Purpur; otherwise asked over RCON
every 5 seconds while anybody is on), once a minute while nobody is, the time and weather, and the server log for joins, leaves,
deaths, advancements and chat. The last 50 events are the feed; every day
gets a journal in the world folder (`.bruh-world/journal/YYYY-MM-DD.jsonl`).
Named places for "near …" are spawn, the builds in the build log, and any you
list in `.bruh-world/places.json` (`[{"name": "Village", "x": 120, "z": -40}]`).

**BRUH Sight (Paper and Purpur).** The add-on builds a small plugin of its
own and puts it in `plugins/` on every start. It answers the panel from the
running server over a private local connection (loopback only, with a token
in `plugins/BruhSight/`). Where everybody is is then a second old instead of
five. Each player also comes with the block and creature under their
crosshair, what they hold and carry, what is near them, and the blocks they
just placed or broke. Looking at blocks, an edit's undo snapshot and the
spyglass read the world as it is now, unsaved builds included. The plugin
changes no block. What it adds to the game is the companion's thoughts and questions:
`companion_thought` shows one step of its work in a small bubble over the
companion's allay, which hovers by what it is building. Everybody in the game
sees it. A short "thinking" never
shows, and a finished line goes after a few seconds. `give_journal` hands
out a book that opens the whole stream of thought. A question asked where there
is no room for pads opens as a page of pictures to pick from. None of these is
saved with the world. On vanilla, Fabric, Forge and Folia the panel reads RCON and the saved
world as it always did, and a step of work shows on the action bar.

**Chat in other shapes.** A plugin or a Skript script that rewrites the chat
format or the join messages (nicknames, ranks: `[Not Secure] Dad: hi`,
`[Admin] ~Dad » hi`, `System chat: Dad is here`) is still read: a line is
chat when it says so (`[Not Secure]`, Paper's chat thread) or names somebody
playing, and the name it shows is matched back to who is playing (the player
whose name it is, a nickname already tied to one, the one player whose name
contains it, or the only person on). Somebody `list` shows who never got a
join line is added to the feed anyway. **When the log cannot be heard** —
players are on and their join line never came, or the log has said nothing
for five minutes — the Dashboard says why at the top, the companion's card
says that it may miss chat, and the `world_feed` sensor carries
`listening: false` and `listening_problem` with why.

**The build log** (`.bruh-world/builds.json`) is the list of what the
companion builds: title, part of the engine, status (queued,
building, done, failed), progress, the build's box, start and finish, notes
and a picture. When a job with a box is marked done, the panel saves the
world and draws the box from above out of the region files into
`/config/www/minecraft/<job>.png` (shown as `/local/minecraft/<job>.png`).
The panel's API is `GET /api/world`, `GET /api/world/journal[?day=]`,
`GET|POST /api/builds`, `GET|PATCH|DELETE /api/builds/<id>` and
`POST /api/builds/<id>/render`.

**The Morph card.** When brAIn's Morph dashboard is installed the add-on puts
`custom:morph-minecraft-world` in `/config/morph/cards`: the world's time,
day and weather, who is on and where, what is being built with pictures
of what it finished, the feed, and when the world was last saved and backed
up. No TPS, no latency, no buttons.

### The companion contract

BRUH Minecraft is a server first: with nothing else installed it runs no
companion, shows none, and logs nothing about one. A **companion** — brAIn's
Minecraft faculty when brAIn is installed, or anybody's automations — plays
in the world through two lanes and no other: the add-on **tells** Home
Assistant what happens in the game as plain events, and it **does** what it
is asked through the services below. It decides nothing: who is family, when
to greet, what to say, bedtime, budgets, the model and what to remember are
the companion's.

**Events** (fired for every game happening the panel reads, whether or not
anything listens; `t` is Unix seconds, `time` the same as ISO 8601 UTC,
`world` the active world):

| Event | Data |
|-------|------|
| `bruh_minecraft_chat` | `player` (who is playing, or null when the name a script showed could not be matched), `name` (the name the line showed, a nickname perhaps), `text`, `verified` (the server checks the account behind that name), `why_unverified` |
| `bruh_minecraft_join` | `player`, `verified`, `why_unverified` |
| `bruh_minecraft_leave` | `player`, `seconds` (how long they played) |
| `bruh_minecraft_death` | `player`, `text` (the death message) |
| `bruh_minecraft_advancement` | `player`, `what`, `text` |
| `bruh_minecraft_place` | `player`, `place` (a named place they walked into), `dimension` |
| `bruh_minecraft_answer` | `player`, `question_id`, `question`, `answer`, `index`, `other` (the first option not chosen), `others`, `options`, `by` (a question was answered, on the pads, on the player's screen or in chat) |
| `bruh_minecraft_point` | `player`, `name`, `verified`, `dimension`, `target` (`{x, y, z, block}` — the first block that is not air or a fluid within 96 blocks, or null), `building` and `room` (the atlas's `{id, name}` there, or null), `eye`, `yaw`, `pitch` (somebody looked through a spyglass) |
| `bruh_minecraft_signal` | `name` (a word: letters, digits, `_`; lower-cased), `data` (the rest of the line, or empty) — a command block ran `say bruh:signal <name> [data]` (below) |

**A long message in parts.** The game caps a chat line at 256 characters,
so while a companion is on, a player can type a longer one as numbered
lines: `1 build a stone tower`, `2 with a spiral staircase`, `3 and a red
roof`, then `end`. Each part is acknowledged in the companion's thought
bubble (or the action bar), not in chat; on `end` the parts, in number
order, go out as **one** `bruh_minecraft_chat` whose `text` is the whole
message and `parts` says how many there were. `cancel` drops it, and one
nobody adds to for 5 minutes is dropped with a line in chat saying so.
Only `1` opens a message, so a line like `10 creepers` said on its own is
ordinary chat.

**A button, a lever or a pressure plate in a build can drive the house**
with no Skript. Wire it to a command block (impulse, *Needs Redstone*) whose
command is

```
say bruh:signal porch_lights on
```

and the server logs `[@] bruh:signal porch_lights on`, which the panel turns
into `bruh_minecraft_signal` with `name: porch_lights`, `data: on`. A second
command block on the lever's *off* side can say `… porch_lights off`. An
automation listens for it:

```yaml
triggers:
  - trigger: event
    event_type: bruh_minecraft_signal
    event_data: {name: porch_lights, data: "on"}
actions:
  - action: light.turn_on
    target: {entity_id: light.porch}
```

Who can fire it: only a command block nobody renamed — its name is `@`,
which no player can have. A player typing the same words in chat
(`<Steve> [@] bruh:signal …`), a player's or the console's `/say`
(`[Steve] …`, `[Server] …`), `execute as <player> run say …` and a command
block renamed in an anvil (`[Porch Button] …`) fire nothing. So a signal is
exactly as trusted as a command block, which only an operator can place or
change; anybody can *press* the button wired to one, which is the point. The
event carries no player and no authority — what `porch_lights` is allowed to
do is the automation's. `say` is seen in chat by everyone on the server
(`[@] bruh:signal …`). The block's position is not in the event (a command
block cannot say where it is), so a name per button is how they are told
apart. The same signal said again within a second (a repeating command block
says it every tick) is one event, and signals are not written to the feed or
the journal.

`verified` is the account check: Java names are real with `online-mode` on (or
a Velocity proxy checking them); Bedrock names when Floodgate signs them in
(Geyser's `auth-type` not `offline`). A name the server does not check is
anyone's to type, so a companion should not take a grown-up's commands under
it. brAIn's **Can ask for anything** (⚙ › Minecraft, per grown-up, off by
default) depends on it: a grown-up with it on gets brAIn's chat from the game
— game modes, items, teleports, any console command, `companion_edit`
anywhere, and the house the way brAIn's own chat would (acting with brAIn's
*act without asking* on; otherwise waiting for a Yes in brAIn › Needs you and on
the phone) — but only while the server checks their name. Unchecked, the
toggle is not used, and brAIn's ⚙ row says so.

**Services** (each answers with what was done and fails with why not):

| Service | Fields | What it does |
|---------|--------|--------------|
| `bruh_minecraft.companion_say` | `to` (a player, a list, or `everyone`), `message`, optional `name`, `colour`, `chime`, `next_join` (not with `everyone`), `by` | `<name> message` in chat to those players, split over a few lines |
| `bruh_minecraft.companion_appear` | `player`, optional `seconds` (3–120), `kind` (greet/visit), `name`, `colour`, `chime` (full/short/none), `text`, `by` | a named, invulnerable, silent allay beside them with a chime, sparkles and a wave, then gone; logged and undoable |
| `bruh_minecraft.ask_choice` | `player`, `question`, optional `options` (two or three labels, or label, picture, item, gift and gift_count), `person`, `name`, `by` | two or three pads beside them on natural ground, an option's `item` floating over its pad (nobody can pick it up; Bedrock players see it too); standing on one for two seconds answers (`bruh_minecraft_answer`). With no room for pads within reach — indoors, on a path, in a protected place — the same pictures open on their screen as items to pick from, which cannot be taken and change nothing they carry; on a server without BRUH Sight the question comes in chat, answered by typing its number |
| `bruh_minecraft.companion_build` | `blocks` (x, y, z and a block each, at most 64), optional `player` (offsets from their feet), `dimension`, `title`, `name`, `by` | into empty space over natural ground, never in a protected place or on or next to a build; snapshotted first when large; logged and undoable |
| `bruh_minecraft.companion_edit` | `blocks` (x, y, z, any block state such as `red_bed[facing=east,part=head]`, optional `mode: remove`) and/or `fills` (boxes x1, y1, z1, x2, y2, z2 and a block; `air` clears), `shapes` (`line` from/to/radius/radius_end, `ellipsoid` center/radii/hollow, `blob` center/radius/density/seed, `cylinder` base/height/radius/radius_top/hollow, `box` from/to/hollow, each with a `block`), optional `player` (offsets from their feet), `dimension`, `title`, `name`, `by`, `job` | a **trusted** edit, for a person the caller trusts to ask for anything (brAIn's "Can ask for anything"): any block anywhere — over what is there, inside or next to a build, in a protected place. Every cell's saved state is read first (and the other half of a bed or door beside one), so Undo puts it all back; an edit whose before cannot be read is not made. 64 blocks or more is backed up first; a backup that fails is said in the answer, never a refusal. Written as `fill` runs along x. At most 131,072 blocks in one edit (one `fills` box at most 32,768); `job` is recorded so `undo_action` can take back every edit of it |
| `bruh_minecraft.look_blocks` | `player` (around them) or `x`, `y`, `z`; optional `size` ([x, y, z], at most 32 × 16 × 32), `dimension` (response only) | every block in the box that is not air, by block state, as runs `[x, y, z, length]` along x — walls, doors, beds, furniture — read from the saved world after a save |
| `bruh_minecraft.undo_action` | optional `id` (the newest undoable one without), or `job` | puts back blocks that still hold what was placed (for an edit, their saved state) and removes the action's entities; with `job`, every edit recorded for it, newest first |
| `bruh_minecraft.companion_progress` | `to` (a player, a list or `everyone`), `text`, optional `percent`, `colour` | a line on their action bar above the hotbar — a long job's progress; never in chat |
| `bruh_minecraft.companion_thought` | `player`, optional `text`, `state` (thinking/working/done/failed/clear), `key` (which line: a job's id, or `talk` for an answer), `title`, `percent`, `name`, `colour` | one step of what it is thinking or doing, in the bubble over its allay and in the journal book; never in chat. Without BRUH Sight a step of work shows on that player's action bar |
| `bruh_minecraft.give_journal` | `player`, `name` (the book's name, at most 32 characters) | a book that opens the companion's whole stream of thought, unless they already have one by that name. Needs BRUH Sight (Paper and Purpur) |
| `bruh_minecraft.companion_bar` | `player`, `key` (a job's id), `text`, optional `percent`, `end` | a boss bar at the top of that player's screen for a long job — its title, last step and percent; Bedrock players see it through Geyser; `end` takes it away, whatever percent it showed. The add-on also takes away by itself a bar whose end did not reach the server, an update that arrives in the minute after the end, a bar not updated for three hours, and at start every companion bar the world saved that it holds no running job for |
| `bruh_minecraft.render_maps` | `player`, optional `scale` (0–4, the map level), `builds: true` or an area `x1`, `z1`, `x2`, `z2`, optional `dimension`, `name` | finished maps, drawn from the saved world exactly as a map carried there would show it (the game's map colours and shading), locked, named and given to the player, who does not move. Maps sit on the game's own map grid, so neighbours hang edge to edge in item frames: the answer's `walls` lays them out (rows A, B… north to south; columns 1, 2… west to east). `builds` is every named build — labels, named places and the build log — or, when none is named, every building the atlas has found. At most 36 maps a call (fewer at higher levels); a part never generated or saved is left blank, as it is in the game |
| `bruh_minecraft.give_spyglass` | `player`, `name` | one spyglass with that name, unless they already have a spyglass by that name |
| `bruh_minecraft.atlas` | `player`, or `x`, `z` (and `y`), optional `dimension`, `radius` (8–256, 64), `query` (response only) | the buildings near (each with its box, name and rooms) and the roads between them, `here` (the building and room the player or point is in), and `matches` for `query` among names, labels and signs |
| `bruh_minecraft.room` | `player`, a `room` id, or `x`, `y`, `z` (response only) | one room in full: floor height and area, the free floor cells, doors, windows, light, furniture, the floor, wall and ceiling blocks, and its kind (bedroom, kitchen, storage, workshop, library or room) |
| `bruh_minecraft.label_place` | `room` or `building` id, or `x`, `y`, `z`; `name`, optional `dimension`, `by` | names it ("Ben's room"); a newer name for the same thing replaces the older |
| `bruh_minecraft.set_zone` | `name`, `x`, `z`, `radius`, `dimension`, `protect`, `kind`, or `delete` | a named place; nothing is ever built inside a protected one |
| `bruh_minecraft.set_companion` | optional `name`, `colour`, `active`, `by`, `model` | who the companion is, for the panel and as the default speaker |
| `bruh_minecraft.get_companion` | — (response only) | identity, places, questions, the action log, what it said, the account check |
| `bruh_minecraft.companion_handover` | optional `done` (response only) | the family list, memory and settings the add-on's own companion kept up to 1.17.7, once; `done` retires them |

The rcon, world and build-log services above are the rest of the lane.

**The atlas.** The panel indexes the saved world in the background, a few
chunks a second, nearest the players first: per chunk the surface, the
placed blocks (planks, bricks, glass, doors, wool, concrete… — not terrain)
and the signs, chests and beds, re-read only when the region file says the
chunk changed, kept in the world's `.bruh-world/atlas/`. From those it works
out buildings, their rooms (enclosed air inside, bounded by walls, doors and
glass) and the roads between them. Every world layout is read — before 26.1
(`world/region`, `DIM-1`, `world_nether`) and 26.1 on
(`world/dimensions/minecraft/<dimension>/region`) — and LZ4 chunks too. A
sign names the room it is in; `label_place` names anything.

**The spyglass.** The add-on puts a small data pack, `bruh_companion`, in
the active world's `datapacks/` and enables it. Looking through any spyglass
tags the player for a moment; the panel asks about it once a second while
someone is on, reads where they look, saves, and fires
`bruh_minecraft_point` with the block they looked at. Nothing is said in
chat. It works for Bedrock players through Geyser.

**Held next to the world, whoever asks.** Every command passes one
chokepoint: only an allay (and a pad's icon) is ever summoned and each carries the tag
`bruh_companion`; only gentle chimes at a capped volume, to one named
player; only the companion's own entities are removed or moved; words go to
named players; blocks change only through the guarded placement or an undo;
gifts are a few safe items, with at most a name; a choice pad's icon is an
item nobody can pick up, and the page of pictures that stands in for pads holds
nothing that can be taken or put in; what a player carries is only ever counted. A **trusted edit** (`companion_edit`) is not the
companion's own act and does not pass that chokepoint — it is the caller's
promise that a person it trusts asked (brAIn sends one only for a grown-up
with "Can ask for anything" whose name the server checks, below) — and what
holds it is the undo: every block it changes is saved before it changes.
When the server stops answering half way through an edit or an undo, the
action keeps its **Undo** and says how many blocks were not reached.
An edit, a look or a build by coordinates without a `dimension` is in its
job's dimension (where that job's earlier edits were), else in the
dimension of the player nearest the coordinates, else the Overworld, and
the answer says which. An edit (and its undo) force-loads the chunks the
server says are not loaded and lets go of the ones it loaded; a cell that
already holds what was asked is not a failure and is left out of the undo;
and a look or an edit reads after a fresh save, never one from before a
change it should see. The companion's entities are swept by tag when
someone joins, so nothing is left behind after a restart (the 1.17.7
engine's tag is swept too).

**The panel.** With brAIn installed, the Dashboard's **Companion** card is
named as brAIn names it and shows what it is doing, the protected places, a
question to ask, and everything it did with **Undo**. Without
brAIn it says, in one line, "Install brAIn to have a companion play in the
world." Panel API: `GET /api/companion` (with `brain`, `listening` and
`headline`), `POST /api/companion/identity`, `/say`, `/appear`, `/ask`,
`/build`, `/edit`, `/look`, `POST /api/companion/actions/<id|last>/undo`,
`POST|DELETE /api/companion/zones[/<name>]`, `GET /api/companion/legacy`,
`POST /api/companion/legacy/retire`. Files: `.bruh-world/companion/`
(`companion.json`, `actions.json`, `questions.json`, `said.json`) and
`.bruh-world/places.json`.

**Renaming the world.** `bruh_minecraft.rename_world` (or asking brAIn to
"rename the world to Our World") renames the active world: the folder takes a
safe form of the name (`Our_World` — a folder holds letters, digits, `_` and
`-`), the server list shows the name as said (the MOTD), the backups move
with it, and the add-on restarts. `POST /api/world/rename` (`{"name"}`).

**What changed.** The version number is in the header beside the name; it
opens the release notes in the panel (`GET /api/changelog`, newest first),
and says "Updated since you last looked" after an update until they are
opened.

### Example automations

**Nightly backup at 04:00:**

```yaml
automation:
  - alias: Minecraft - nightly backup
    triggers:
      - trigger: time
        at: "04:00:00"
    actions:
      - action: bruh_minecraft.backup_now
```

**Stop the server at bedtime**, for whoever is still on at 22:30 and whoever joins after it:

```yaml
automation:
  - alias: Minecraft - bedtime
    triggers:
      - trigger: time
        at: "22:30:00"
      - trigger: numeric_state
        entity_id: sensor.bruh_minecraft_server_players_online
        above: 0
    conditions:
      - condition: time
        after: "22:30:00"
        before: "06:00:00"
      - condition: numeric_state
        entity_id: sensor.bruh_minecraft_server_players_online
        above: 0
    actions:
      - action: bruh_minecraft.say
        data: { message: "Server going to sleep in 60 seconds. Save your work!" }
      - delay: "00:01:00"
      - action: bruh_minecraft.stop_server
```

**Say something in the game** with the action every other notification uses:

```yaml
action: notify.send_message
target:
  entity_id: notify.bruh_minecraft_server_broadcast
data:
  message: "Dinner is ready!"
```

---

## 4. File layout inside the container

```
/config/
├── minecraft  ->  minecraft-worlds/<active_world>/   # symlink to the active profile
├── minecraft-worlds/                                 # all world profiles live here
│   ├── default/                                      # auto-migrated from pre-1.3.0
│   │   ├── server.jar
│   │   ├── server.properties
│   │   ├── eula.txt
│   │   ├── world/ world_nether/ world_the_end/
│   │   └── plugins/
│   └── creative_flat/                                # another profile
│       └── …
├── minecraft-backups/
│   ├── <profile>/git/           # git repo (backup_use_git=true)
│   └── <profile>/archives/      # *.tar.gz (backup_use_git=false)
├── .bruh_minecraft/             # HA bridge shared dir
│   ├── stats.json state.json players.json
│   ├── requests/
│   └── responses/
└── custom_components/bruh_minecraft/   # auto-deployed companion integration

/data/
├── panel/                       # ingress panel state + logs
│   ├── console.log
│   ├── stats.json state.json players.json
│   ├── rcon.secret (0600)
│   └── *.pid *.log
└── server-cache/                # downloaded jars (content-addressed)
```

## 4.1 Service examples

The everyday services with payload examples; every service is listed in section 3. Call from **Developer Tools → Actions** or from an automation.

```yaml
# Broadcast a message to everyone online.
action: bruh_minecraft.say
data:
  message: "Dinner's ready — server going down in 2 minutes."

# Send any Minecraft command over RCON (response comes back in the UI).
action: bruh_minecraft.rcon_command
data:
  command: "weather clear"

# Give an item. Player must be online.
action: bruh_minecraft.give
data:
  player: "Alice"
  item: "minecraft:diamond_pickaxe"
  amount: 1

# Weather: clear / rain / thunder.
action: bruh_minecraft.set_weather
data:
  weather: "clear"

# Time: shortcuts or absolute ticks.
action: bruh_minecraft.set_time
data:
  time: "day"  # or "night", "noon", "midnight", or a number e.g. "12000"

# Take a backup right now (git or archive, per your config).
action: bruh_minecraft.backup_now

# Graceful save + restart. The add-on re-launches the JVM automatically
# unless you also call stop_server.
action: bruh_minecraft.restart_server

# Graceful save + stop. The add-on stops with the server; start the add-on
# again (Settings › Add-ons) to bring it back.
action: bruh_minecraft.stop_server

# Player management (all take `player: "<name>"`):
# bruh_minecraft.op_player, deop_player, kick_player, ban_player,
# pardon_player, whitelist_add, whitelist_remove.

# Teleport a player to another, or everyone to coordinates.
action: bruh_minecraft.teleport
data: { player: "Steve", to_player: "Alex" }

# Who is on right now (response data).
action: bruh_minecraft.get_status
response_variable: server
```

## 4.2 More automation examples

**Low-TPS alert** — if the TPS drops below 15 for a minute, notify the admin.

```yaml
automation:
  - alias: Minecraft - lag alert
    triggers:
      - trigger: numeric_state
        entity_id: sensor.bruh_minecraft_server_tps_1m
        below: 15
        for: "00:01:00"
    actions:
      - action: notify.mobile_app_pixel
        data:
          title: "Minecraft server lagging"
          message: "TPS 1m is {{ states('sensor.bruh_minecraft_server_tps_1m') }}"
```

**Auto-stop when idle for 30 min** — saves CPU when the kids are off the server.

```yaml
automation:
  - alias: Minecraft - auto-stop on idle
    triggers:
      - trigger: numeric_state
        entity_id: sensor.bruh_minecraft_server_players_online
        below: 1
        for: "00:30:00"
    actions:
      - action: bruh_minecraft.stop_server
```

**Take a backup right before a command that changes a lot.** `backup_now` answers when the backup is made, and a backup that fails stops the script before the command. A command from Home Assistant has no place of its own: `~` is the world's spawn point, so say whose place is meant with `execute at`.

```yaml
script:
  minecraft_safe_fill:
    sequence:
      - action: bruh_minecraft.backup_now
      # a stone floor of 21 by 21 blocks under Steve's feet
      - action: bruh_minecraft.rcon_command
        data:
          command: "execute at Steve run fill ~-10 ~-1 ~-10 ~10 ~-1 ~10 minecraft:stone"
```

**Assist voice control** — the [brAIn](https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/brain/) add-on pairs with this to let you say "tell everyone dinner's ready" and have it hit the `say` service. See the brAIn docs for setup; no config change needed on the Minecraft side.

## 4.3 Security considerations

- **The panel only answers Home Assistant.** This add-on uses `host_network: true` so Bedrock clients can find the server on your LAN, which also puts the panel's port on your LAN. Ingress authenticates the people who arrive through Home Assistant; it has no say over someone who types the IP directly. Since 1.15.0 the panel refuses any request that didn't come through the Supervisor, judged by the connection's own peer address. Before that, `http://<your-ha-ip>:8099` reached arbitrary RCON, world deletion and backup restore with no login at all — if you ran an earlier version on a network with guests or untrusted devices on it, assume it was reachable.
  - Two paths stay public because they must be: `/pack/<name>`, which Minecraft clients fetch the resource pack from, and `/api/health`, which reports liveness and nothing else.
  - Refusals are logged. If the panel seems dead when you open it by IP, that is why — open it from the Home Assistant sidebar instead.
- **AppArmor is on** (it was disabled before 1.15.0). The profile denies the container what a host escape needs — mounting, kernel modules, raw sockets, kernel tunables, the Docker socket — while leaving the JVM free to do JVM things. It does not restrain what a plugin can do to your *world*; see the plugin note below.
- **RCON is loopback-only on Paper, Purpur and Folia, and on the LAN on Vanilla, Fabric and Forge.** Paper and its forks bind it to `127.0.0.1:25575` through `rcon.ip`; the other server types have no such setting, so with `host_network: true` port 25575 answers on every interface of the HA host. Either way it needs the password: 32 random letters and digits (about 190 bits) generated on first boot and stored at `/data/panel/rcon.secret` (mode 0600). RCON is unencrypted, so **never forward 25575 on your router**; if you set `rcon_password` yourself, make it long and random.
- **The RCON password is in your configuration folder.** Minecraft reads it from each world's `server.properties`, so a Home Assistant backup that includes the configuration, and a copy of `/config/minecraft-worlds/`, hold it. Left out are `/data/panel/rcon.secret` and the console log in the add-on's own backup, the world zips from **Download**, and the world snapshots (those taken by version 1.21.7 and earlier do hold it). After giving any of these to somebody, set a new `rcon_password` on the **Configuration** tab and restart the add-on.
- **Ingress auth** — the panel inherits whatever authentication your Home Assistant instance uses; there's no separate login.
- **Offline mode on the internet is dangerous.** If you forward port 25565 publicly with `online-mode: false`, anyone who guesses a username can join as that player — including OPs. Keep offline mode LAN-only, or put the server behind a Velocity/Waterfall proxy that handles auth.
- **Plugin URLs run with full server permissions.** Only add URLs you trust from the `plugins:` option. 1.2.5+ verifies downloads start with the ZIP magic bytes so a rate-limit HTML page can't be saved as a jar, but a malicious signed jar can still compromise the server.
- **World backups live under `/config/minecraft-backups/`** (bind-mounted to your HA host). Git mode keeps a history with commits; copy the whole dir off-host for true disaster recovery. They hold the plugins' settings, so a password you put in one is in them too; key files and the RCON password are not.

## 5. Troubleshooting

### `EULA not accepted yet` in the startup log

The add-on is idling on purpose — open the sidebar **Minecraft** panel and the first-run wizard asks you to accept the EULA and walks you through the rest. Alternatively, set `eula: true` in the add-on **Configuration** tab.

### `address already in use: bind: 0.0.0.0:25565`

Something else (another server or a duplicate copy of this add-on) is already listening on the Minecraft port. Stop that program. The add-on uses the host's network, so its ports cannot be changed: not on the **Network** tab, and `server-port` is set back at every start.

### The panel says "Online" but players can't connect from the internet

Port forwarding is your router's job, not Home Assistant's. Forward `25565/tcp` (Java Edition) and `19132/udp` (Bedrock) from your public IP to your HA host. Before you do, read about offline mode and port 25575 under *Security considerations* above.

### TPS sensors stay unavailable

TPS is reported by Paper/Purpur/Folia's `/tps` command. If you run `vanilla`/`fabric`/`forge`, the sensor will stay null.

### Backups are slow

If your world is huge, switch to tar-archive mode (`backup_use_git: false`) which is cheaper on CPU but larger on disk. Git mode is best for small-to-medium worlds that change slowly.

### Restore did not restart the server

A restore stops the server, writes the world, then starts it again, whatever `auto_restart_on_crash` is set to. If it stays down, open the add-on's **Log** tab: the restore's output and any error are there. Start the add-on again to bring it back.

### Add-on exits immediately after "Installing configured plugins"

Before 1.2.5 this was a hard crash caused by a single bad plugin URL killing `run.sh` through `set -e`. As of 1.2.5, per-plugin failures are isolated, logged, and counted:

```
[INFO]: Plugin: NickNamer.jar -> https://.../NickNamer.jar
[WARNING]: Plugin install failed for https://.../NickNamer.jar — continuing
[WARNING]: 1 plugin(s) failed; see logs above. Server will start anyway.
```

If you see a failure:

- **Check the `[install-plugin]` line** — it says what the site answered (`github.com answered 404`), that it did not answer in time, or that it served HTML instead of a jar. Each attempt is capped at a minute.
- **GitHub `/releases/latest/download/X.jar` URLs only work if an asset is named *exactly* `X.jar`** — many projects version their filenames (`NickNamer-5.15.0.jar`), in which case the `latest/download/` shortcut 404s. Use a pinned versioned URL or the project's own mirror.
- **Rate-limit HTML pages (GitHub anonymous limits) are rejected** — a jar must start with `PK`. The add-on refuses to install a ~10 KB HTML blob masquerading as a jar.

Even on total failure the Minecraft server will launch without the plugin, so you can fix the URL and restart.

### iOS Bedrock hangs on "Connecting multiplayer server…"

Checklist in order of likelihood:

1. **MTU.** Set `geyser_mtu: 1200` in the add-on options and restart — the default 1400 gets fragmented by many home Wi-Fi routers mid-handshake.
2. **Ghost session from a previous hang.** If you get *"You are already connected to this server!"* on the retry, the add-on's auto-kicker should clear it within a second (enabled by default via `auto_kick_ghost_sessions`). Manual fallback: open the panel → Players tab → type the name → action `Kick`. Or type `kick <name>` in the Console tab.
3. **Connection-throttle.** If the iOS client retries rapidly and gets *"Slow down, you're connecting too fast!"*, drop `connection-throttle` to `0` (LAN-safe) on the world, on the panel's Properties tab. It's 4000 ms by default.
4. **Apple Family Sharing / shared Xbox account.** Two iOS devices signed into the same Microsoft account share a gamertag and the server will only accept one at a time. Give each device its own Microsoft/child account or sign out of Xbox on the second device and set a distinct offline username in Minecraft → Settings → Profile.
5. **Resource-pack URL.** An unreachable `resource-pack` address makes iOS hang silently. On the panel's **Properties** tab, clear `resource-pack` and `resource-pack-sha1`, or set `require-resource-pack` to **Off**.

### `signal only works in main thread of the main interpreter`

Fixed in **1.2.0**. The old RCON client (`mcrcon`) used `signal.SIGALRM` for its timeout, which can't be set from worker threads — so the ingress panel's command bar crashed with this message. The add-on now ships a thread-safe RCON implementation (`scripts/rcon_client.py`) and no longer depends on `mcrcon`.

### Out-of-memory crashes

Increase `memory_mb`. Typical sizing:
- 4 players, vanilla world: 2048 MB
- 10 players, some plugins: 4096 MB
- 20+ players, heavy plugin pack: 6144–8192 MB
