"""Download diagnostics: schedules and polling state with personal data left out.

Only an allowlist of fields is exported. The district's raw records may hold
names, addresses, stop names or other fields this integration never reads,
and none of them leave Home Assistant. Students are numbered rather than named,
and bus positions are reduced to their age.
"""
from .const import VERSION
from .model import get

ENTRY_FIELDS = ("url", "school_guid", "district_id", "district_name", "timezone")
ROUTE_FIELDS = ("Direction", "Days", "BusStopTime", "PickupTime", "DropoffTime")
PREFERENCE_FIELDS = ("MSRouteShiftMinutes", "MSRouteShiftStart", "MSRouteShiftEnd")


def _iso(value):
    return value.isoformat() if value is not None else None


def _routes(record):
    routes = get(record, "Routes", []) or []
    if not isinstance(routes, list):
        return f"unexpected {type(routes).__name__}"
    return [{key: get(route, key) for key in ROUTE_FIELDS if get(route, key) is not None}
            for route in routes if isinstance(route, dict)]


def build_diagnostics(coordinator):
    client = coordinator.client
    entry = coordinator.entry
    now = client.now()
    plans = client.plans() if client.account else {}
    raw_students = get(client.account, "Students", []) or []
    if not isinstance(raw_students, list):
        raw_students = []
    by_id = {str(get(raw, "RecordID")): raw for raw in raw_students if isinstance(raw, dict)}
    data = coordinator.data or {}
    students = {}
    for number, sid in enumerate(sorted(set(data) | set(by_id)), start=1):
        student, raw, p = data.get(sid), by_id.get(sid), plans.get(sid)
        record, cached = client.schedule_record(raw) if raw is not None else (None, False)
        position = student.position if student else None
        students[f"student_{number}"] = {
            "returned_by_district": raw is not None,
            "uses_cached_schedule": cached,
            "routes": _routes(record) if record is not None else None,
            "plan": None if p is None else {
                "morning": p.morning, "afternoon": p.afternoon, "status": p.status,
                "active": p.active, "next_start": _iso(p.next_start),
                "next_morning": _iso(p.next_morning), "next_afternoon": _iso(p.next_afternoon)},
            "polling_status": student.polling_status if student else None,
            "schedule_status": student.schedule_status if student else None,
            "vehicle": student.vehicle if student else None,
            "route_active": student.active if student else None,
            "gps_status": student.status if student else None,
            "gps_age_seconds": round((now - position.timestamp).total_seconds()) if position else None,
        }
    preferences = client.schedule_preferences() or {}
    return {
        "integration_version": VERSION,
        "entry": {key: entry.data.get(key) for key in ENTRY_FIELDS},
        "options": dict(entry.options),
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "now": _iso(now),
            "logged_in_at": _iso(client.authenticated_at),
            "last_check": _iso(client.last_check),
            "schedule_day": _iso(client.schedule_day),
            "failed_vehicles": sorted(client.failed_vehicles),
        },
        "schedule_preferences": {key: get(preferences, key) for key in PREFERENCE_FIELDS},
        "students": students,
    }


async def async_get_config_entry_diagnostics(hass, entry):
    return build_diagnostics(entry.runtime_data)
