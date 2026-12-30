# Security policy

## Reporting a vulnerability

**Please do not open a public issue for a security problem.**

Report it privately through GitHub's
[private vulnerability reporting](https://github.com/bruhautomation/BRUH-HA-Apps/security/advisories/new)
on this repository. That opens a thread only you and the maintainers can
see, and it is where a fix and an advisory can be prepared together.

What helps:

- Which add-on, and which version (the version shown in the Supervisor).
- What an attacker can do with it, and what access they need first — on
  the LAN, on the Home Assistant host, or already inside a container.
- The smallest steps that show it happening.

We will acknowledge within a week, and keep you updated as we work on a
fix. If you would like credit in the advisory, say so and give us the name
or handle to use.

## Supported versions

The latest released version of each add-on is the supported one. Home
Assistant only offers the version in `config.yaml`, so fixes ship as a
version bump and reach users through the normal add-on update.

## What these add-ons can reach

These add-ons run with real authority over a Home Assistant install, and
knowing where the boundaries are is most of knowing what counts as a bug.

**brAIn** runs Claude Code with read/write access to `/config`, and,
depending on the options you enable, to `/share`, `/media`, other add-ons'
configuration, and the Home Assistant API as an admin. It signs in to your
Anthropic account and stores that credential in the add-on's `/data`. It
is, by design, an agent that can change your home. The security boundary
is Home Assistant's own authentication: nothing brAIn exposes should be
reachable without it. Its panel answers Home Assistant's ingress proxy and its
own container, and refuses every other add-on on the internal network, reads
included. The exceptions are the watchdog's `/api/health` and two routes that
lend BRUH Browser the sign-in, which check that add-on's token.
Capture (off by default) records what the analyst was sent and what it
answered, redacted as it is written, and keeps it in `/data`; nothing reaches
`/share` until a person presses Export, and nothing leaves the machine at all.
Claude Code runs as the unprivileged `claude` user while brAIn's panel runs as
root, and the panel has one route that changes file ownership: `POST /api/own`
hands a file under `/config` (or `/addon_configs`, `/share`, `/media` and
`/addons`, while the options that give brAIn those folders are on) to the
`claude` user and gives that owner write permission, so Claude can edit what Home Assistant or another add-on saved
as root. It answers only loopback, read off the socket rather than any header,
so only processes inside the add-on's own container (the edit and shell hooks
and `brain own`) can reach it. It checks the file it actually opened, refusing
special files, hard-linked files, anything outside those folders, `.storage`,
`.cloud`, brAIn's credentials, `secrets.yaml` and the recorder database; a
symbolic link is resolved once and its target has to pass the same checks. The
panel also re-owns, about once a minute and without the route, the top-level
YAML in `/config` (never a link, `secrets.yaml` or a hard-linked file) and each
add-on's own folder under `/addon_configs`.

**BRUH Minecraft** runs a JVM that loads third-party plugin jars, and it
uses `host_network: true` so Bedrock clients can find the server on the
LAN. Its management panel answers Home Assistant's ingress proxy and this
container; another add-on on the internal network may read it and change
nothing. The resource-pack path and a liveness endpoint are deliberately
public.

**BRight** uses `host_network: true` so LIFX discovery — a UDP broadcast
whose replies come back to the sender's own address — works at all, which
puts its panel on a real port on the host. Every route answers Home
Assistant's ingress proxy and loopback, matched on the connection's peer
address rather than on any header a caller can set; another add-on on the
internal network may read the panel and change nothing, and **no prefix is
public**. It reads your music under `/media` and writes one file there (the
calibration click track, in `/media/bright/`), reads and writes its own
`/config/.bright/` for the integration bridge, and calls the Home Assistant
API to list entities, play media and toggle the switch-driven lights a show
uses. It holds no credential of its own. Its panel port is assigned by the
Supervisor rather than fixed.

**BRUH Print** takes `usb: true`, which maps the host's `/dev/bus/usb` into
the container so it can write raster data to a DYMO LabelWriter's bulk
endpoint. Its panel runs as **root**, because those device nodes carry the
host's own root:root ownership — there is no udev in the container to
re-own them — and a process at UID 1000 cannot open them for writing. That
is bounded rather than dismissed: no port is published, everything that
prints or changes something answers Home Assistant's ingress proxy only, and
`panel_admin: true` means the caller is already a Home Assistant admin who
holds the Supervisor API. Another add-on on the internal network may read the
panel and draw a label preview, and nothing more. The file-IPC
bridge, which reads request files written from outside the container, runs
at UID 1000 and never touches USB. BRUH Print holds no credential of its
own, reads and writes its own `/data` and `/config/.bruh_print/`, and writes
one file under `/config/www/bruh_print/` (the Lovelace card).

**BRUH Bambu Studio** runs Bambu Studio on a virtual X screen inside its
container. The VNC server that reads that screen listens on **loopback
only** and has no password of its own, because the only route to it is the
panel's websocket bridge, which answers Home Assistant's ingress proxy only,
with `panel_admin: true`. Bambu Studio itself opens websites (MakerWorld),
so the panel also refuses a request that a web page in its own container
sends it. No port is published and there is no host
networking; another add-on on the internal network may read the panel, and can
neither open the screen nor change anything. It holds one kind of
credential: each printer's LAN **access code**, kept in
`/data/secrets/printers.json` (mode 0600) and excluded from Home Assistant
backups. What a person types inside Bambu Studio itself (a printer's code, a
Bambu sign-in) is part of that program's own settings in `/data/home`, which
are in the backup. It talks to the printers outbound only (MQTT on 8883 and FTPS on
990, both TLS; the printers' certificates are self-signed per device and are
not verified, the access code being what authenticates). It downloads Bambu
Studio from Bambu Lab's GitHub releases over HTTPS and unpacks it without
mounting anything. Everything after the first-boot filesystem layout runs at
UID 1000. Starting a print, stopping one, raw G-code and slicing are refused
to a voice-level brAIn agent, and every acting tool is kept from brAIn's
unattended runs.

Its optional **Design** tab runs Python that brAIn writes (a CadQuery part
script). brAIn answers those requests with reading tools only and never
writes or runs anything itself; the add-on parses each script first and
refuses any import other than CadQuery, cadkit, math and numpy and any use of
`open`, `eval`, `getattr` or underscore attributes, then runs it in a
separate process with an empty environment (no `SUPERVISOR_TOKEN`), a CPU
time limit and a cap on what it may write. That check is a guard against a
model wandering, not a sandbox against an adversary: the words that drive it
come from an admin, in a panel only an admin can open.

**BRUH Browser** runs a real Google Chrome that the household signs in to
its shops with, and Claude Code signed in with a Claude account, both in its
`/data` (left out of backups). Errands come from a person on its page, or
from brAIn with a bearer token in `/config/.bruh_browser/api_token` (mode
0600, UID 1000); the live screen and its websocket answer Home Assistant's
ingress (admin-only) and nothing else. The container itself is not trusted
either, because the Chrome that opens websites runs in it. A purchase needs a person's approval twice over: brAIn's action
gate always asks before `browser_purchase` (in every mode, YOLO included),
and the add-on refuses a purchase errand without a finished, recent, unused
cart and its exact total. The model's tools are the Claude in Chrome tools
only, without JavaScript execution or file upload, and a hook refuses
order-placing clicks in an errand without approval — best-effort text
matching, which a coordinate click or an oddly labelled button can pass.
An errand may instead drive the screen
directly (pictures, mouse, keyboard through xdotool; no DevTools protocol, no
shell, no files): the same approvals apply, and the hook then reads only the
model's own description of what it clicks, which is weaker. When an errand
stops to ask a person, a picture of the screen (a browser signed in to the
household's sites) is handed to brAIn with the add-on's token, kept under
`/media` for a day at most, and sent to the notifier brAIn uses.
Chrome normally runs with `--no-sandbox` there, because an app container
cannot give it user namespaces; its AppArmor profile and container are the
boundary, and a compromised renderer would hold the shop sessions and the
Claude sign-ins.

**BRUH Task Manager** asks for `hassio_role: manager`, the narrowest role
that can restart or stop another app, and for `host_pid: true`. The
Supervisor only applies `host_pid` while the user has switched the add-on's
**Protection mode off**; with it on (the default) the container has its own
process list like any other. Its own `process_view` option is off by
default too, so nothing reads the host's processes until a person has
turned both switches. With both on it can see every process on the machine
and its command line, and send signals; its AppArmor profile denies reading
any other process's environment or memory (`/proc/*/environ`, `/proc/*/mem`,
`/proc/*/root`), so other apps' tokens stay out of reach, and the kernel
also asks the receiving app's profile before a signal is delivered. End
process is a third switch, off by default, and is refused in code for Home
Assistant, the Supervisor, its plugins, the operating system, the kernel,
any container it cannot name, and each app's own init. The panel runs as
root so a signal can reach root processes; no port is published, ingress is
authenticated and the panel is `panel_admin: true`. The add-on rates 5 of 8
in the store. `host_pid` costs two of those points whether Protection mode is
on or off, which is said on its Settings page.

**BRUH Cooking** is a shell script with `hassio_role: default`: it reads
`/supervisor/info` to find brAIn, posts its discovery, and copies the
`bruh_cooking` integration into `/config`. It publishes no port and has no
panel of its own. The integration runs inside Home Assistant Core and talks
to Breville's cloud with the account's login session, which is kept in the
config entry rather than the password; its diagnostics redact the account's
email, names, ids, tokens, serial numbers and network addresses. Anyone who
can use Home Assistant can start and stop a cook through the appliance's
entities, as with any switch; untested models are monitor-only until an
admin allows control, and saving or deleting a preset is admin-only.

**BRUH Garden** keeps its database in the add-on's `/data` and is in Home
Assistant's backups. No port is published; the gateway in front of the app
answers Home Assistant's ingress proxy, and `/api/ha/` answers the bearer
token in `/config/.bruh_garden/api_token` (mode 0600). Every signed-in Home
Assistant user sees the page, not only admins. The database route takes a
table, columns and values, each checked against the schema and bound, never
SQL. It asks Open-Meteo for the forecast with the house's latitude and
longitude; nothing else leaves the machine. The app runs as an unprivileged
user.

**BRUH Cast** publishes two ports, and neither can manage anything. On 9555
an Echo Show proves it holds the screen key inside an encrypted channel
(Noise `NNpsk0`) before anything is read from it; the key reaches the device
through Home Assistant. On 8112 a browser gets one static page and a six-digit
code, and sees nothing else until an administrator lets that code in; from
then on it is known by a secret it made up, of which only a hash is kept.
That port is plain HTTP, so somebody who can listen to the home network could
read the pictures and the secret: publish it nowhere else. A screen that was
let in can use what it shows, like a tablet left signed in. The pages are
drawn as a Home Assistant user the integration makes for it, which is not an
administrator and can sign in only from the local network, and a screen
cannot leave the dashboards it may see or the site of a web page an
administrator added. The browser runs without its own sandbox (a container
has none to give) as an unprivileged user that can read no secret. The
sign-in and the screens' keys are in `/data/secrets`, kept out of backups.

**BRUH Twinkly** finds lights by asking every address on the networks the
Supervisor reports for `/xled/v1/gestalt`, then talks to them over plain HTTP
and UDP: Twinkly's local interface has no encryption, and anybody on the
network can drive those lights already. No port is published. The page's
changes answer Home Assistant's ingress only (admins); another add-on on the
internal network may read the page and draw a preview, and nothing more.
`/api/ha/` takes the token in `/config/.bruh_twinkly/api_token`. Its panel
runs as root inside its container and holds no other credential.

**BRUH Books** publishes port **8109** on purpose, without a sign-in: anybody
on your home network can open the shelf, read the books and say how far they
got. Do not forward that port. Adding, renaming and removing books goes
through Home Assistant's sidebar (admins) unless `manage_from_network` is
turned on. It has neither the Supervisor's nor Home Assistant's API, sees only
`/media`, and holds no credential. A book is a file from outside: archives
are read against size limits, chapters are cleaned before they are stored,
and the page's Content-Security-Policy runs no script but its own.

**BRUH Boxes** keeps the household's projects and what they cost in a SQLite
file in `/data`. No port is published; its page answers Home Assistant's
ingress proxy only, not even a read from another add-on, and `/api/ha/` takes
the token in `/config/.boxes/api_token`. Every signed-in Home Assistant user
sees and can change the list (`panel_admin: false`), and the History says who
did. Nothing leaves the machine.

**BRUH Photos** reads shared albums from Google Photos and iCloud over HTTPS,
with nobody signed in, and saves them in `/media`. Every address it asks,
redirects included, must be Google's or Apple's. A file is saved only when it
says it is a picture or a video, under a name the app makes itself, and the
app moves or removes only files in its own record. No port is published; its
page answers Home Assistant's ingress proxy only (admins), not even a read
from another add-on, and `/api/ha/` takes the token in
`/config/.bruh_photos/api_token` and never says an album's link. An album's
link is all anybody needs to see it: the links are in `/data`, which is in
the app's backups.

Things we consider vulnerabilities:

- Any management endpoint answering a caller who has not authenticated to
  Home Assistant.
- Anything that escapes an add-on container to the host.
- Credential disclosure — the Anthropic OAuth token, the RCON password,
  the terminal password, `SUPERVISOR_TOKEN` — to a lower-privileged
  caller, a log, or a backup.
- Command or path injection reachable from a non-admin input, including
  from a voice command or an automation payload.

Things that are working as intended, and are documented rather than fixed:

- An admin using the brAIn terminal can run anything the container can.
  That is what the terminal is.
- brAIn has one role, not per-user roles. Every Home Assistant admin sees
  the same panel, the same chat session, the same memory, and the same
  **Fix it** button — the panel is `panel_admin: true`, and "admin" is
  the entire access model. There is no per-admin separation to bypass,
  so two admins seeing each other's chats is by design; if that matters
  in your household, HA's own user roles are the boundary to use.
- `dangerously_skip_permissions: true` ("Let brAIn act without asking", also
  in the panel's ⚙ → Terminal & chat) removes Claude's confirmation prompts in
  the terminal and the chat. The option says so, says where the guard on
  protected entities stops for a shell command, and defaults to off.
- Minecraft plugins you install run with the server's full authority. The
  AppArmor profile limits what that means for the *host*, not for the
  world.
- BRight sends LIFX packets to bulbs on your LAN without authenticating to
  them. That is the LIFX LAN protocol: it has no authentication, and any
  device on the network can already drive those bulbs.
- BRUH Print's panel runs as root inside its container, for the reason
  above. An admin who can reach that panel can already reach the Supervisor
  API, so it does not widen what an authenticated caller can do — but it
  does mean a bug in the panel is a root bug in that container, which is
  why it is worth reporting.
- BRUH Print writes to whatever DYMO printer is on the USB bus. It has no
  way to authenticate to one; USB printers do not offer that.
- BRUH Task Manager with Level 2 on and Protection mode off can see every
  process's command line, which occasionally carries a password somebody
  typed into an app's setting. That is what showing a process means; the
  Settings page says so before the switch is turned on, and the environment
  and memory, where secrets usually live, stay denied. The process list goes
  only to the panel's own page; another app that asks for it gets none.

## Hardening we already apply

- AppArmor profiles on every add-on, denying mount, kernel module
  loading, raw sockets, kernel tunables and the Docker socket. BRUH Print's
  additionally names `/dev/bus/usb` explicitly rather than leaving it to the
  blanket `file,` rule, so a future edit narrowing that rule cannot silently
  take away the one capability the add-on exists for.
- The brAIn terminal port is unpublished by default and requires HTTP
  Basic auth when published.
- The panels of brAIn, BRUH Minecraft, BRight, BRUH Print, BRUH Bambu Studio, BRUH
  Browser, BRUH Twinkly, BRUH Cast, BRUH Boxes, BRUH Photos, BRUH Task Manager and BRUH Garden take a
  change only from Home Assistant's ingress proxy (or their own container),
  read off the connection's peer address. Being on the add-ons' internal
  network is not enough. The paths that are public on purpose are named above
  (Minecraft's resource packs and liveness, BRUH Books' shelf).
- Every path BRight is handed from the wire — a folder to scan, a track to
  play — is confined to `/media` before any filesystem call.
- Every image a BRUH Print label references is resolved and checked against
  its own uploads folder before it is opened: a label file is data from
  outside, even when the outside is the person's own laptop.
- Credentials are excluded from Home Assistant backups via
  `backup_exclude`.
- Claude Code runs as an unprivileged user (UID 1000), not root.
- Background listeners use an explicit tool allow-list rather than
  `--dangerously-skip-permissions`.
- CI runs a small safety suite on every pull request (`tests/`: the action
  gate, protected entities, redaction, secret and injection checks in
  `tests/test_security.py`) and validates the AppArmor profiles. CodeQL's
  security queries run weekly on any public clone of this repository.
