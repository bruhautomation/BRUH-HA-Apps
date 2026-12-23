"""Constants for the bruh_task_manager integration. No Home Assistant imports."""
from __future__ import annotations

from pathlib import Path

DOMAIN = "bruh_task_manager"

# The add-on writes this; /data is invisible to Core, so it is mirrored here.
STATE_FILE = Path("/config/.bruh_task_manager/state.json")

SCAN_INTERVAL_SECONDS = 15

# Every entity's id, by the key its unique id ends in. They are asked for by
# name rather than left to Home Assistant to derive from the device's name
# (and, in newer versions, its area), because a derived id once came out as
# a bare "sensor_<n>" for one entity while its siblings got these.
ENTITY_IDS = {
    "cpu": "sensor.bruh_task_manager_cpu",
    "memory": "sensor.bruh_task_manager_memory_used",
    "swap": "sensor.bruh_task_manager_swap_used",
    "busiest_app": "sensor.bruh_task_manager_busiest_app",
    "busiest_app_cpu": "sensor.bruh_task_manager_busiest_app_cpu",
    "most_memory": "sensor.bruh_task_manager_most_memory",
    "runaway_app": "binary_sensor.bruh_task_manager_runaway_app",
}


def is_generic_entity_id(entity_id: str) -> bool:
    """Whether ``entity_id`` is Home Assistant's nameless fallback
    (``sensor.sensor`` or ``sensor.sensor_<n>``): an id nobody chose, so
    one that may be replaced without undoing a person's rename."""
    domain, _, object_id = entity_id.partition(".")
    if object_id == domain:
        return True
    head, _, tail = object_id.rpartition("_")
    return head == domain and tail.isdigit()
