"""Insight cards on disk: reading them, saving a run, its history."""
from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path

import atomic_write
import feedback_store
import numfmt
import onboarding
import prompt_store
import textclip
import user_categories
from categories import get_category

import areas.card_mirror as card_mirror_area
import areas.insights as insights_area
from areas.options import (
    INSIGHTS_DIR, MAX_CUSTOM_KEPT, eff_keep_days, eff_keep_runs,
)
from areas.jobs import _STAMP_RE, _history_dir, _insight_path

log = logging.getLogger("brain")


def all_categories() -> list[dict]:
    """The cards this home actually has, in creation order.

    Empty until onboarding finishes. A fresh install ships NO cards: brAIn
    studies the home first and then proposes cards grounded in what it
    found, because a generic card about a house it has never looked at is
    noise on every run.

    Shipped cards the user removed are left out everywhere this feeds —
    the dashboard, "Refresh all", and the scheduler — so a removed card is
    as gone as a deleted one, minus the part where its definition ships in
    the code and can be restored.
    """
    if not onboarding.is_onboarded():
        return []
    return prompt_store.visible_categories() + user_categories.load()


def resolve_category(cat_id: str) -> dict | None:
    """Effective category for generation: shipped (with overrides) or user-defined."""
    if get_category(cat_id):
        return prompt_store.effective_category(cat_id)
    return user_categories.get(cat_id)


def load_insights() -> list[dict]:
    """All stored insights: standard categories in canonical order, then
    user-defined insights (creation order), then custom asks (newest first)."""
    out: list[dict] = []
    custom: list[dict] = []
    files = {p.stem: p for p in INSIGHTS_DIR.glob("*.json")}
    for cat in all_categories():
        p = files.pop(cat["id"], None)
        if p:
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                # A file mid-write, or one that is not valid JSON, is left out of this
                # listing and picked up by the next one.
                pass
    for stem, p in files.items():
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # leftovers are ad-hoc Ask cards; orphaned user-* files (definition
        # deleted mid-write) and files belonging to a removed shipped card
        # are skipped rather than shown as ghost cards
        if (isinstance(obj, dict) and obj.get("id")
                and not stem.startswith("user-") and not get_category(stem)):
            custom.append(obj)
    custom.sort(key=lambda i: i.get("generated_at", ""), reverse=True)
    return out + custom


# How many other cards a card is told about, and how much of each.
OTHER_CARDS_MAX = 10
OTHER_CARD_SUMMARY_CHARS = 140


def _card_made(stamp) -> str:
    """`Tue 13 Oct 1:11 PM`, the window a card's figures were read in."""
    try:
        made = time.strptime(str(stamp or "")[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return ""
    # The time in the house's clock: a run is handed times already in the
    # style it is asked to write (#2497).
    return (time.strftime("%a ", made) + str(made.tm_mday)
            + time.strftime(" %b ", made) + numfmt.house_clock(
                made.tm_hour, made.tm_min))


def _other_cards_block(insight_id: str, covers: dict | None = None) -> str:
    """The other cards on the dashboard, by title and summary, for a run.

    A card was written blind to its neighbours, so two cards about one
    air conditioner on one day told the homeowner two stories. The card
    files are already on disk (the listing reads them on every poll), so
    this costs one read of each and no Claude turn. Empty when there is
    nothing else, or nothing could be read.

    A card about the same device or system as this one (``covers``,
    `_shares_subject`) is listed first and in full — its figures and the
    time they were read — because a water card that quoted the septic
    pump at 48 gal beside the pump's own card at 50, and a heat card beside
    an older one still saying the heat pump had not run "by 1:11 PM", were
    each written without the other's numbers to agree with.
    """
    try:
        cards = load_insights()
    except Exception:  # noqa: BLE001 — a list nobody could read is no list
        return ""
    shared, rows = [], []
    for card in cards:
        if not isinstance(card, dict) or card.get("id") == insight_id:
            continue
        title = str(card.get("title") or "").strip()
        if not title:
            continue
        if insights_area._shares_subject(card, covers) and len(shared) < OTHER_CARDS_MAX:
            figures = "; ".join(
                f"{h.get('label')}: {h.get('value')}"
                + (f" ({h.get('delta')})" if h.get("delta") else "")
                for h in card.get("highlights") or []
                if isinstance(h, dict) and h.get("label"))
            made = _card_made(card.get("generated_at"))
            shared.append(
                f"- {title}" + (f" (read {made})" if made else "")
                + f" — {str(card.get('summary') or '').strip()}"
                + (f"\n  Figures: {figures}" if figures else ""))
            continue
        if len(rows) >= OTHER_CARDS_MAX:
            continue
        summary = textclip.clip(str(card.get("summary") or "").strip(),
                                OTHER_CARD_SUMMARY_CHARS)
        rows.append(f"- {title}" + (f" — {summary}" if summary else ""))
    if not rows and not shared:
        return ""
    parts = []
    if shared:
        parts.append(
            "OTHER CARDS ABOUT THE SAME DEVICE OR SYSTEM AS THIS ONE. Where "
            "this card speaks of it, quote these figures and say the time "
            "they were read, or say in one clause why yours differ (a later "
            "reading, a different window). Never lead with that device "
            "unless it is this card's own subject, and never name or "
            "mention another card:\n" + "\n".join(shared))
    if rows:
        parts.append(
            "OTHER CARDS ON THIS DASHBOARD, read beside this one. Do not make "
            "this card about the same device or question as one of them; "
            "where yours touches one, use its figures or say in one clause "
            "why yours differ. Never name or mention another card:\n"
            + "\n".join(rows))
    return "\n\n".join(parts)


def save_insight(insight: dict) -> None:
    path = _insight_path(insight["id"])
    atomic_write.write_json(path, insight)
    card_mirror_area._mirror_card(insight)  # keep the /local dashboard-card copy fresh
    # keep only the newest N custom insights
    customs = sorted(
        (p for p in INSIGHTS_DIR.glob("custom-*.json")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in customs[MAX_CUSTOM_KEPT:]:
        try:
            old.unlink()
        except OSError:
            # Trimming is opportunistic; a file that will not delete is retried the
            # next time a card is saved.
            continue
        # An asked card has history and refinements now, and a trimmed
        # card's leftovers are data about a card nothing can open.
        card_mirror_area._unmirror_card(old.stem)
        shutil.rmtree(_history_dir(old.stem), ignore_errors=True)
        feedback_store.clear(old.stem)
    _write_history_copy(insight)


def _write_history_copy(insight: dict) -> None:
    """Dated copy under history/<id>/<stamp>.json so past runs stay browsable.

    Asked cards keep history too: once a card can be refined, the version
    it replaced is the one thing somebody may want back. load_insights()
    never sees the history/ subdir (its glob is non-recursive). Setting
    either keep option to 0 disables history entirely.
    """
    if eff_keep_runs() <= 0 or eff_keep_days() <= 0:
        return
    stamp = str(insight.get("generated_at", "")).replace(":", "-")
    if not _STAMP_RE.match(stamp):
        return
    hdir = _history_dir(insight["id"])
    try:
        atomic_write.write_json(hdir / f"{stamp}.json", insight)
    except OSError as exc:
        log.warning("could not store history run for %s: %s", insight["id"], exc)
        return
    _prune_history(hdir)


def _prune_history(hdir: Path) -> None:
    """Keep at most eff_keep_runs() files, none older than eff_keep_days()
    (age judged by the filename stamp — lexicographic order matches time)."""
    keep_runs, keep_days = eff_keep_runs(), eff_keep_days()
    files = sorted(hdir.glob("*.json"), key=lambda p: p.name, reverse=True)
    cutoff = time.strftime(
        "%Y-%m-%dT%H-%M-%S", time.localtime(time.time() - keep_days * 86400))
    for i, path in enumerate(files):
        if i < keep_runs and path.stem >= cutoff:
            continue
        try:
            path.unlink()
        except OSError:
            # A run that will not delete is retried on the next prune.
            pass
