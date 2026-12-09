"""GPS map tracker for each student's assigned bus."""
from homeassistant.components.device_tracker import TrackerEntity
from homeassistant.components.device_tracker.const import SourceType
from .entity import StudentEntity, setup_students


async def async_setup_entry(hass, entry, async_add_entities):
    setup_students(entry, async_add_entities, lambda c, sid: [BusTracker(c, sid)])


class BusTracker(StudentEntity, TrackerEntity):
    _attr_icon = "mdi:bus-school"

    def __init__(self, coordinator, student_id):
        super().__init__(coordinator, student_id, "bus_location")

    @property
    def source_type(self):
        return SourceType.GPS

    # Availability follows the integration (API reachable, student present).
    # No usable position is a normal state between routes, so the tracker
    # reports no location (state "unknown") instead of becoming unavailable.
    @property
    def _shown_position(self):
        student = self.student
        if student is None or student.position is None or student.status == "clock_mismatch":
            return None
        if student.status != "fresh" and not self.coordinator.entry.options.get("show_stale", True):
            return None
        return student.position

    @property
    def latitude(self):
        position = self._shown_position
        return position.latitude if position else None

    @property
    def longitude(self):
        position = self._shown_position
        return position.longitude if position else None

    @property
    def extra_state_attributes(self):
        student = self.student
        if not student:
            return {}
        return {"vehicle_id": student.vehicle, "gps_status": student.status,
                "last_gps_update": student.position.timestamp.isoformat() if student.position else None,
                "route_active": student.active, "location_represents": "assigned_bus_not_student"}
