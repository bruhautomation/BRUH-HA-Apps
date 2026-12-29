"""The device each set of lights is, shared by its light and its look picker."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TwinklyCoordinator


class TwinklyEntity(CoordinatorEntity[TwinklyCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: TwinklyCoordinator, tree_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._tree_id = tree_id
        self._attr_unique_id = f"{tree_id}_{key}"
        tree = coordinator.tree(tree_id) or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, tree_id)},
            name=tree.get("name") or "Twinkly",
            manufacturer="Twinkly",
            model=tree.get("product") or None,
            sw_version=tree.get("firmware") or None,
        )

    @property
    def tree(self) -> dict:
        return self.coordinator.tree(self._tree_id) or {}

    @property
    def available(self) -> bool:
        return super().available and not self.coordinator.away and bool(self.tree.get("online"))


def track_new_trees(coordinator: TwinklyCoordinator, add_entities, make) -> None:
    """Add entities for every set of lights now, and for any added later in
    the panel, without a reload."""
    known: set[str] = set()
    coordinator.known.append(known)

    def check() -> None:
        new = [
            t["id"] for t in (coordinator.data or {}).get("trees", [])
            if t.get("id") and t["id"] not in known
        ]
        if new:
            known.update(new)
            add_entities([make(tree_id) for tree_id in new])

    check()
    coordinator.async_add_listener(check)
