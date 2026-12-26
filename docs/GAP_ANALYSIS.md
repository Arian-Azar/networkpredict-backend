# Gap analysis

## Found in the received code

| Problem | Resolution |
|---|---|
| `import-cesnet` read any path on the server | Paths are confined to `CESNET_SOURCE_ROOT` |
| Model file paths were returned by the API | Removed from responses |
| `file_reference` was returned by the dataset API | Replaced by `has_file` |
| Time gaps shifted lag features onto the wrong timestamps | Series is aligned to the interval before feature building |
| Uploaded CSV files were stored but never imported | Imported by the worker |
| Superusers had the viewer role | Superusers are saved as admin |
| No token authentication for Flutter | Expiring DRF token added |
| No predictions, alerts or dashboard | Added |
| No pagination | Added to list endpoints |

## Changed behaviour

- List responses are now paginated objects instead of plain arrays.
- `file_reference` is no longer part of the dataset representation.
- `import-cesnet` returns `202` and runs in the worker.
- Network deletion is admin only and returns `409` when history exists.

## Not implemented

- Experiment cancellation (optional in the specification).
- `interval` resampling and entity filters on the traffic endpoint.
- A 24-step lag feature; the existing Week 2 feature set was kept.
- User management endpoints; roles are managed in Django admin.
- Server-side reports; the client exports CSV.

## Open items

- CESNET lookup table names and columns are unverified against real files.
- Docker Compose has not been run; tests used a locally installed PostgreSQL 16.
- TrafficRecord has no separate entity id: each CESNET entity is one network.
