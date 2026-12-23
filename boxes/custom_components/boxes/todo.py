"""The boxes as a Home Assistant to-do list, which Assist can also add to.

The list holds every open box and the 20 finished last. Home Assistant's
"Clear completed items" asks to delete those 20, which here would erase the
record of what was done and what it cost, so finished boxes are deleted only
in Boxes itself.
"""

from __future__ import annotations

from datetime import date

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import BoxesEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([BoxesTodo(hass.data[DOMAIN][entry.entry_id], "list")])


def _item(box: dict) -> TodoItem:
    return TodoItem(
        uid=box["id"],
        summary=box["text"],
        status=TodoItemStatus.COMPLETED if box["done"] else TodoItemStatus.NEEDS_ACTION,
        due=date.fromisoformat(box["date"]) if box["date"] else None,
        description=box.get("notes") or None,
    )


class BoxesTodo(BoxesEntity, TodoListEntity):
    _attr_name = None
    _attr_translation_key = "list"
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    @property
    def todo_items(self) -> list[TodoItem]:
        return [_item(box) for box in (*self.boxes, *self.finished)]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        await self.coordinator.act("add", {
            "text": item.summary,
            "date": item.due.isoformat()[:10] if item.due else None,
            "notes": item.description or "",
        })

    async def async_update_todo_item(self, item: TodoItem) -> None:
        old = next((i for i in self.todo_items if i.uid == item.uid), None)
        if old is None:
            raise HomeAssistantError("That box is no longer in the list.")
        change: dict = {}
        if item.summary and item.summary != old.summary:
            change["text"] = item.summary
        if item.due != old.due:
            change["date"] = item.due.isoformat()[:10] if item.due else None
        if (item.description or None) != old.description:
            change["notes"] = item.description or ""
        if change:
            await self.coordinator.act("update", {"box": item.uid, **change})
        if item.status and item.status != old.status:
            done = item.status == TodoItemStatus.COMPLETED
            await self.coordinator.act("complete" if done else "reopen", {"box": item.uid})

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        finished = {box["id"] for box in self.finished}
        if finished.intersection(uids):
            raise HomeAssistantError(
                "Finished boxes are kept as your record. Delete one by opening it in Boxes."
            )
        for uid in uids:
            await self.coordinator.act("delete", {"box": uid})
