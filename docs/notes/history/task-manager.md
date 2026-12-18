# BRUH Task Manager specifics: history moved out of docs/notes/task-manager.md

What some rules in `docs/notes/task-manager.md` cost to learn: the first version that got them wrong and the test that once held them. None of it is needed to follow the rules; it is here for the next person who wonders why the security rating, the static routes or the Level 1 demo read the way they do. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite, except `tests/task_manager_fake.py`, which was kept for the demo panel; the rules they enforced still hold.

## The manifest

- **It rates 5, and the test says so rather than exempting it quietly**. `TestSecurityRating.EXPECTED_BELOW_SIX` listed BRUH Task Manager by name at 5 and failed on any further drop, so the low rating was a recorded decision instead of a silent exemption. The test went with the suite in November 2026.

## The panel and the demo

- **Static files are bound to their routes, never looked up from `request.path`**. The first cut looked the file up from the request path and, mounted under a prefix, answered `app.js` with the page. `measure-task-manager.mjs`, which mounts the demo under an ingress-shaped prefix and fails on an unstyled page, is how it was caught.
- **`tests/task_manager_fake.py` is a Home Assistant OS machine on disk and a Supervisor over HTTP.** The first measure run drew the Level 1 demo with the host's processes visible, a Level 2 the Supervisor would never grant with Protection mode on; `private_namespace()` exists because of it.
