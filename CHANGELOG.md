# Changelog

Each version's section becomes the notes of its GitHub release.

## 0.5.5

- Updating an expired password no longer logs a Home Assistant warning about the integration having an update listener. The update listener is gone, and Home Assistant reloads the integration itself after a password update.
- Saving changed integration options now reloads the integration, which signs in to the district again. The polling buttons and the polling-minutes numbers on the school device still apply immediately, without a reload.
- The manifest lists a category (public transport), so people can browse for the integration.

## 0.5.4

- **Manual setup no longer pre-fills a district.** The API URL and district GUID start empty and are required, so credentials go only to the district the user enters. The step description shows an example of each. The unused default URL, GUID and timezone constants are gone.
- The timezone field on both setup forms is pre-filled with your Home Assistant timezone as a suggestion rather than a schema default, and a value you typed is kept if the form returns with an error.
- The "endpoint not found" error no longer names a specific district.

## 0.5.3

- The district timezone is resolved once, with Home Assistant's `dt_util.async_get_time_zone`, when the integration starts and when setup validates it. Polling no longer calls `ZoneInfo()` on the event loop, which could do blocking file I/O on every refresh.
- Setup rejects an unknown timezone with the same **invalid timezone** error as before, using the same helper. If a saved timezone stops resolving later, the integration shows a translated setup error naming it.
- **Pickup and drop-off times show unknown, not unavailable, when there is no upcoming stop**, for example a student with only a morning route. They still become unavailable when the district stops returning the student.
- **Polling status and Schedule status no longer have an "Unknown" option.** An unrecognized value now reports Home Assistant's own unknown state. Automations comparing against `unknown` keep working.
- Icons moved to `icons.json` (icon translations), and the polling-minutes error is translated. The icons themselves are unchanged.
- Line endings are LF throughout, with a `.gitattributes` to keep them that way.
- Internal: the options listener is named for what it does (it applies options without reloading), and a failed setup attempt logs at debug, since the form already shows the error.

## 0.5.2

- The bus location shows **unknown** instead of **unavailable** when there is no position to show, such as between routes when the district has no bus assigned, a hidden stale position, or a clock mismatch. It becomes unavailable only when the district API cannot be reached.
- **Download diagnostics** exports each student's raw route days and times, the computed schedule and polling state, without names, logins, record IDs, addresses, stop names or coordinates.
- `hacs.json` lists the countries the district directory covers (US, CA), and the HACS check runs with no skipped checks, as required for the Marketplace default list.

## 0.5.1

- Student devices link to the school device with `via_device_id`, removing the Home Assistant deprecation warning about `via_device` ahead of its removal in 2027.8.

## 0.5.0

- Each student is now a child device of a school device named after the district.
- The school device replaces the earlier "polling controls" device and keeps its identifier, so upgrades rename it in place and keep all entity IDs.

## 0.4.5

- Day codes like `MTHF` are read as Monday, Tuesday, Thursday and Friday. Previously `TH` was read as Thursday and Tuesday was dropped.

## 0.4.4

- The polling status and schedule status sensors show plain-language text in the UI. Automations still see the same underlying values.
- When a schedule has several issues, the sensor shows the most important one and lists all of them in the new `schedule_issues` attribute.

## 0.4.3

- First release installable through HACS.
