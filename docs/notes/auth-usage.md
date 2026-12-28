# brAIn: credentials, sign-in and usage figures

The three (four) credential stores, the sign-in flows, the usage-limits tracker, its User-Agent, backoffs and renewals, and how a missing figure is said.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/auth-usage.md` before changing what it holds.

## Credential stores

- **`backup_exclude` is where credentials go to not be in a backup.** HA backups are unencrypted unless the user opts in, then get copied to cloud storage and support tickets. Paths are relative to `/data`. What was said to brAIn is kept out the same way, so a new file or folder that holds conversations goes on the list with it: `chat-trash/` (1.23.0) and `chat-archive/` (5.5.115) were added without it, and whole transcripts were in every backup.
- **An access token that has lapsed is not a credential that is gone, and reading it as one made a verdict unclearable by obeying it** (`usage-limits-tracker._credential_state` / `MASKED_BY_REFRESH`). The account sign-in's access token lives for hours and its refresh token mints the next one (the next bullet). […]
- **A credential that is shaped right is not a credential that works, and the two orders differ on purpose.** `engine.get_auth` (the chat) reads the panel's store first and the CLI's own `.credentials.json` last; `brain-auth-env.sh` (the terminal) reads the CLI's file *first*, because a `claude /login` done in that terminal is the most recent thing the person did there and an older pasted token must not override it. […]
- **"Can this credential be used" and "did this sign-in just produce one" are different questions, and one answer served both.** `_cli_credentials_present` counting a lapsed access token beside a refresh token as usable is right for `get_auth` — it is what unlocks the panel — and wrong for the two callers asking something else. […]
- **There are three credential stores, and anything that authenticates has to read all three.** A sign-in lands in Claude Code's own `.credentials.json`, in the panel's `/data/secrets/claude_auth.json`, or in the `/config/.brain/secrets/claude_auth.json` that `ha login` shares — `engine.get_auth` and `brain-auth-env.sh` both walk that list in that order, and so must anything else. […]
- **"Where is the Claude CLI" had two answers and one of them was the bare name.** […]

## The usage tracker: one request, the right User-Agent

- **A credential reachable by four paths is still one credential, and a retry loop cannot tell.** […]
- **The endpoint buckets its rate limits by User-Agent.** A UA of our own (`brain/1.0`) lands in the bucket the endpoint keeps for strangers: a 429 wall after a few hours with quota to spare, which looks from inside like a daily meter and is not one; the statusline-tool ecosystem polls the same endpoint at 1–5 minute cadences sustainably by sending the UA Claude Code itself sends. […]

## The usage tracker: 429s, backoff and stale readings

- **A sensor that goes unavailable has to leave something behind that says why** — HA hides the attributes of an unavailable entity, so the reason goes with it; the `Usage tracker` diagnostic sensor never goes unavailable because its whole job is to be readable when the other four are not. Readings expire after two hours (`usage_store.LIMITS_MAX_AGE_S`), and a single failed poll leaves a fresh reading alone to age out rather than blanking four working sensors.
- **A 429 is not a failure to retry — retrying is what sustains it**, so it escalates 1/2/4/8/12 hours (`RATE_LIMIT_BACKOFF_S`, the last rung repeating) rather than sharing the ordinary cadence, and every step must exceed `POLL_INTERVAL` or a *failing* tracker asks more often than a working one, and `Retry-After` may only ever *lengthen* a rung, up to `RETRY_AFTER_MAX_S` (the last rung, which also caps a backoff resumed after a restart): the endpoint sends `Retry-After: 0` while still refusing, so obeying it literally is how a tracker retries straight back into the limit it was just told about. […]
- **A wall of 429s that lasts a day is asked about twice a day, and an estimate says how old it is** (`RATE_LIMIT_BACKOFF_S`, `RETRY_AFTER_MAX_S`, `usage_store.limits_problem`'s `estimate_since`, `estimateFor` in app.js). On the ladder above, the last rung repeating, a day of 429s is two requests, not a request every few hours each sustaining the wall. Every place the figure is shown as an estimate (the pill's label, the popover, ⚙'s usage line) says for how long: from the last real reading going stale, or from the verdict when there never was one.
- **The backoff waits are all longer than the 2-hour staleness window, so during any 429 streak the sensors *will* go unavailable — and that moment has to arrive with its reason.** […]

## The usage tracker: when to ask

- **A figure that only moves when a run spends tokens is a figure to ask about when a run ends, not every five minutes** (`usage_store.nudge` / `journal.is_claude_run` / `usage-limits-tracker._wait`). A short timer re-asks an unchanged question nearly every time, against an endpoint Claude Code itself calls only on demand, because *nothing moves it but a run*. […]

## The usage tracker: renewing the account credential

- **The run that was supposed to renew the account credential never opens that file, so the tracker renews it itself** (`usage-limits-tracker._renew` / `_refresh_request` / `_write_credentials`). […]
- **A 429 from the token endpoint is a promise of quiet, not a failure to retry** (outcome `RATE_LIMITED` → status `RENEWAL_LIMITED`, `oauth_renewal_rate_limited`; `RENEWAL_BACKOFF_S`, `RENEWAL_BACKOFF_FILE`): treated as FAILED it is asked again on the next pass, and a pass comes after every finished run, so one rate-limited renewal becomes a hundred requests in a day sustaining the limit while the figures go unreported. […]
- **And "wait" has a clock on it now** (`_error_since` → `usage_store.STUCK_AFTER`): every failure writer rewrites its stamp, so without it nothing in the file says how long a verdict has stood, and *between refreshes* is a true sentence for twenty minutes and a fault after a day — `error_since` is written when the code changes and kept across every rewrite **and a restart** (a restart is the first thing anyone tries and must not make a day-old verdict look new), `needs_nothing` takes it, and past three hours the popover, the health sensor and `brain doctor` stop calling it fine and name the log. The API key gets no clock because it can never clear.
- **The 429 ladder gets no clock on its verdict, and a day of it gets a sentence instead** (`usage_store.OVERDUE_AFTER` / `OVERDUE_DETAIL`, `limits.overdue`). […]
- **And the one writer this adds has to stand down for the other** (`engine.SIGNIN_HOLD_FILE` / `_hold_renewals` / `tracker._signin_in_progress`): the guided sign-in reads the credentials file *changing* as the exchange having succeeded (`_signed_in_here` fingerprints it in `start()`), so a renewal landing mid-flow would say *Connected!* about a code nothing had exchanged. […]

## The usage tracker: refusals and what the body says

- **A status code is not a verdict, and the body is where the verdict is.** […]
- **A settled refusal stops being asked**: the verdict is remembered against the credential that earned it, so the tracker sends nothing rather than a request an hour forever, and because the memory is keyed on the *credential* and not on the poll, a real sign-in is tried on the very next pass. […]

## Signing in

- **The panel can perform the sign-in that reads your usage** (`engine.FLOW_MODES` / `SetupTokenFlow.start(mode)`). […]
- **An escape sequence is a BOUNDARY, and stripping it to nothing captured four letters of prose as part of the credential** (`signin_text.strip_ansi` / `find_oauth_token`). `claude setup-token` writes no `.credentials.json` at all — it prints a long-lived token to export — so what the guided flow scrapes off the pty *is* the credential, and one wrong character is a 401 on every run brAIn makes afterwards. […]
- **The sign-in link is recognised by its host and by having a query, never by the query's shape** (`signin_text.extract_oauth_url`, `engine.LINK_TIMEOUT`). Claude Code 2.1.358 prints `authorize?<one word>` with no `=`, and the rule that wanted one left every new house on "Preparing sign-in…". A link that never comes is an error after a minute, never a wait.
- **There is one place to sign in: the panel's sign-in screen** (`openSignIn`, `syncAskSignIn`). Signed out, Ask is a card with a button to it, a chat turn the CLI refuses for its sign-in draws the same button, and `brain-first-run.sh` marks Claude Code's first run as done when it hands over a token, because that first run asks for a sign-in whatever it was given.
- **A verdict nothing re-earns is a verdict nothing can correct.** […]

## Hooks and the memory extractor

- **A hook is not handed the credential its CLI was started with, so a Claude run started from one has to fetch it** (`brain-memory-extract.py`'s `cli_credential` / `child_env`). Claude Code builds a hook's environment from its own and drops `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_API_KEY` on the way (measured on 2.1.293: an ordinary variable reaches the hook, those two never do). […]
- **A credential the hook cannot read is the panel's to supply, and on an AppArmor host it cannot read one** (`brain-memory-extract.read_cli_credential` / `queue_request`, `panel/extract_requests.py`, `server._drain_extract_requests`). […]

## How a missing figure is said

- **A fallback that is silent is a fallback read as the real thing.** When the tracker cannot report, `usage_store.budget_state` slides to the local estimate — brAIn's own insight runs against a rough plan allowance — and rendered as an ordinary percentage with the weekly half gone it reads as the real figure. […]
- **Missing usage figures that need nothing are never a reason and never a sign-in** (`brief._health_reason` / `usage_line` / `SIGN_IN_CODES`, `state_from(usage=)`). The brief's model reads the tracker's last word through `get_health`, and a verdict read from a cache or an older mirror can carry the usage problem without `needs_nothing` — so a 429 could go out as "sign in again". […]
- **Where the session went is by household name, from one table, checked against every writer** (`usage_store.SPEND_GROUPS` / `SPEND_IDS` / `SPEND_PREFIXES` / `spend_group` / `_breakdown`, `spendRows`). […]

## Lending the sign-in to BRUH Browser

- **The account sign-in is lent to BRUH Browser as an access token, and brAIn stays the only one that renews** (`panel/sibling_login.py`, `server.h_sibling_claude_login`, `usage-limits-tracker.py --renew-under`). […]
- **A renewal that did not happen for BRUH Browser says which kind, and is logged** (`h_sibling_claude_login`, `sibling_login.EXPIRED_WHY`). A rate-limited token endpoint and a revoked session have different remedies, so the tracker's one word travels in the answer (`renewal`) and its stderr goes to the panel log. Asking brAIn something in the chat is the other way to renew: the CLI refreshes its own file on a run.
- **The same token gate carries a stuck errand's picture** (`h_sibling_browser_help`): see `docs/notes/browser.md`. `tests/test_browser_shared_login.py::TestAStuckErrandsPictureGoesOnlyWhereBrainSendsIt` holds who may ask and where the picture goes.
