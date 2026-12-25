"""Repair flows for the brAIn integration.

Two of them. The first is a fixable repair that restarts Home Assistant
from Settings → System → Repairs when the integration files have been
updated. The second ends a **finding** from the same page: `findings.py`
raises one issue per row that is a decision waiting on somebody, and the
flow here is where the three answers a person can give from outside the
panel are offered.

The flow writes nothing to the findings store and could not if it wanted
to — the store is the panel's, on the other side of a port Home Assistant
cannot reach. A press drops a *request* through `requests.write_request`,
exactly as a tick in the To-do app and a button on a notification do, and
the panel applies it through the same `_end_finding` the Findings tab's
own buttons use. One ending, one implementation, three front doors.
"""

from __future__ import annotations

import logging
from functools import partial

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.http import current_request
from homeassistant.config import async_check_ha_config_file
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .findings import ISSUE_PREFIX, issue_id_for, mark_answered
from .requests import signed_in, write_request

_LOGGER = logging.getLogger(__name__)

# Every ending a finding can be given from outside the panel, in the
# order the menu offers them. They are `requests.ACTIONS` less Reply and
# nothing new: anything that starts WORK — a fix run, a regeneration —
# belongs behind the panel where the thing it starts can be watched.
#
# Which of them a given dialog SHOWS is the add-on's call, not this
# file's: the mirror row carries the answers the panel's own card offers
# (`answers`, decided once in the add-on's `answers.py`), the watcher
# stamps them onto the issue, and the flow shows that subset in this
# order — and in the add-on's own words for each (`labels` on the issue,
# off `answers.REQUEST_LABELS`, the one table the card and a phone read
# too). A battery therefore gets *Add to To Do · Ignore · Snooze ·
# Dismiss*, and a change brAIn made gets *Done* — the same buttons as Needs
# you, because a finding asking two different questions on two surfaces is
# the confusion the feed's redesign was written against (#452). An issue
# raised by an older add-on carries no list and gets `DEFAULT_ACTIONS`, the
# classic three, under the translated words.
FLOW_ACTIONS = ("confirm", "todo", "fixed", "wrong", "snooze", "ack")
DEFAULT_ACTIONS = ("fixed", "wrong", "snooze")
# The one option that answers nothing, last on every menu: it puts the
# issue under Repairs' own "ignored" list (Home Assistant's Ignore, the
# same thing its ⋮ menu does for an issue with no dialog) and writes no
# request, so the card stays in brAIn's Needs you exactly as it was. Every
# other option is an answer, and a dialog with no way to close it without
# one teaches people to press "Not a problem here" when they meant later.
DISMISS = "dismiss"

# "Remind me tomorrow", in hours. The same default the panel's own snooze
# uses; a box asking for a number would be a form in front of the one
# answer that exists to be quick.
SNOOZE_HOURS = 24

# How the answer is labelled in the add-on's log, beside `todo` and
# `notification`.
VIA = "repairs"

try:
    from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
except ImportError:
    # HA versions before 2022.9 don't have the repairs module.
    # Provide a stub so the module can still be imported without errors.
    from homeassistant.data_entry_flow import FlowHandler as RepairsFlow  # type: ignore[assignment]

    ConfirmRepairFlow = RepairsFlow  # type: ignore[assignment,misc]


class RestartRequiredRepairFlow(RepairsFlow):
    """Repair flow that restarts Home Assistant to load updated integration files."""

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """Handle the first step."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """Handle the confirm step - restart HA when user clicks the button."""
        if user_input is not None:
            # Home Assistant refuses to restart on an error in its
            # configuration, and says so only in its log. Asked first, so the
            # person is told and the issue stays. (Waiting for the restart
            # call instead would never answer: under the Supervisor it
            # returns after Home Assistant has gone.)
            problem = await async_check_ha_config_file(self.hass)
            if problem:
                return self.async_abort(
                    reason="invalid_config",
                    description_placeholders={"error": problem[:500]},
                )

            # The marker is left for the next start, which clears it once the
            # new version is the one running.
            try:
                await self.hass.services.async_call("homeassistant", "restart")
            except Exception:
                _LOGGER.exception("Failed to restart Home Assistant")
            return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
        )


class FindingRepairFlow(RepairsFlow):
    """End one finding from Settings → System → Repairs.

    A menu rather than a confirm, because a finding has three honest
    answers and a page that only offered "dismiss" would teach people to
    dismiss the ones they meant to correct — which is the whole argument
    behind `✕ Wrong` carrying a note on the tab.

    Two details are load-bearing. **The press is the consent**: nothing is
    written until a menu option is chosen, and what is written is a
    request the add-on applies, never a change to the store. And the issue
    is **remembered as answered** before it is deleted, because the row
    stays on the mirror until the add-on has drained the request — without
    that, the next poll would raise the issue again and the dialog would
    reappear seconds after being closed.
    """

    def __init__(self, ts: int, text: str = "",
                 answers=None, labels=None, assistant: str = "") -> None:
        self._ts = int(ts)
        self._text = text
        self._assistant = str(assistant or "").strip() or "brAIn"
        self._answers = tuple(str(a) for a in (answers or ()))
        self._labels = ({str(k): str(v) for k, v in labels.items() if v}
                        if isinstance(labels, dict) else {})

    def menu_labels(self) -> dict[str, str] | None:
        """The menu in the add-on's own words for each press — the words
        the card on Needs you carries (#452) — or None when the issue was
        raised by an older add-on that sent none, and the dialog falls back
        to its translated words."""
        options = self.menu()
        if not self._labels or any(o not in self._labels for o in options):
            return None
        return {o: self._labels[o] for o in options}

    def menu(self) -> list[str]:
        """The options this dialog shows, in `FLOW_ACTIONS` order: the
        add-on's own answers for the row where it stamped any, and the
        classic three otherwise. Never empty — a dialog with no way to
        answer is a row nobody can clear."""
        chosen = [a for a in FLOW_ACTIONS if a in self._answers]
        return (chosen or list(DEFAULT_ACTIONS)) + [DISMISS]

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=self.menu_labels() or self.menu(),
            description_placeholders={"text": self._text,
                                      "assistant": self._assistant},
        )

    async def async_step_todo(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """"It's real and I'll get to it" — the feed's own *Add to
        to-do*, applied by the add-on through the same door."""
        return await self._answer("todo")

    async def async_step_ack(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """"Got it" on a change brAIn made."""
        return await self._answer("ack")

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """"Yes" to a question filed as a finding — one of Morph's
        suggestions, or a question the Resident asks."""
        return await self._answer("confirm")

    async def async_step_fixed(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        return await self._answer("fixed")

    async def async_step_snooze(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        return await self._answer("snooze", hours=SNOOZE_HOURS)

    async def async_step_wrong(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """"You have misread my house" — with an optional reason.

        The box is never required, for the reason the tab's is not: "not a
        problem here" needs no essay, and a mandatory field turns a
        one-press dismissal into a chore and fills up with "no". What is
        typed reaches the memory inbox as a correction, which is the half
        that teaches.
        """
        if user_input is None:
            return self.async_show_form(
                step_id="wrong",
                data_schema=vol.Schema({vol.Optional("note", default=""): str}),
                description_placeholders={"text": self._text,
                                      "assistant": self._assistant},
            )
        return await self._answer("wrong", note=str(user_input.get("note") or ""))

    async def async_step_dismiss(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        """The panel's own Dismiss: the card leaves brAIn as well, and
        nothing is recorded — no memory line, no rule — so a problem
        comes back only if brAIn sees it again (a question is not asked
        again). For the transient ones: a device that went offline for a
        minute, a reading that passed."""
        return await self._answer(DISMISS)

    async def _answer(self, action: str, note: str = "",
                      hours: float = 0) -> data_entry_flow.FlowResult:
        # A dialog is answered over Home Assistant's own web page, so who is
        # signed in is on the request being answered.
        request = current_request.get()
        ok = await self.hass.async_add_executor_job(
            partial(write_request, self.hass, self._ts, action,
                    note=note, via=VIA, hours=hours,
                    person=request is not None
                    and signed_in(request.get("hass_user"))))
        if not ok:
            # The shared volume would not take it. Aborting leaves the
            # issue exactly where it was, which is the honest outcome: an
            # entry that vanished over an answer nothing recorded is the
            # one ending with no way back.
            return self.async_abort(reason="cannot_write")
        mark_answered(self.hass, self._ts)
        # Deleted here as well as by the flow manager, so the entry going
        # away does not depend on a core detail this file cannot see.
        ir.async_delete_issue(self.hass, DOMAIN, issue_id_for(self._ts))
        return self.async_create_entry(title="", data={})


def _finding_ts(issue_id: str) -> int | None:
    """The finding a `finding_<ts>` issue is about, or None.

    An issue id is a string off the registry, so the tail is an int or
    this is not one of ours — the same rule `finding_requests.parse`
    applies to every field another process wrote.
    """
    try:
        return int(issue_id[len(ISSUE_PREFIX):])
    except (TypeError, ValueError):
        return None


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the appropriate repair flow for a given issue."""
    if issue_id == "restart_required":
        return RestartRequiredRepairFlow()
    if issue_id.startswith(ISSUE_PREFIX):
        ts = _finding_ts(issue_id)
        if ts is not None:
            # `data` is what `findings.py` stamped on the issue, so the
            # dialog can name the finding without going back to the
            # mirror — and an issue raised by an older build that carries
            # none still ends the right row, because the ts is in the id.
            return FindingRepairFlow(ts, str((data or {}).get("text") or ""),
                                     (data or {}).get("answers") or (),
                                     (data or {}).get("labels") or None,
                                     str((data or {}).get("assistant") or ""))
    if issue_id.startswith("user_"):
        # Issues created via brain.create_repair_issue: confirming
        # simply acknowledges and removes the issue.
        return ConfirmRepairFlow()
    return RepairsFlow()
