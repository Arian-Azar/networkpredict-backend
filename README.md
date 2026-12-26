# NetworkPredict AI - Backend

Django + DRF modular monolith for network traffic forecasting and capacity alerting.

## Requirements

- Python 3.12
- Docker with Docker Compose (PostgreSQL 16)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # fill in real values
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
python manage.py migrate
python manage.py createsuperuser   # superusers get the admin role
```

Run the API and the worker in two terminals. Without the worker, uploads,
CESNET imports and experiments stay queued.

```bash
python manage.py runserver
python manage.py run_ml_worker
```

`run_training_worker` is kept as the same command under its earlier name.
`--once` drains the queue and exits; `--stale-after` (minutes, default 60)
controls when a `running` experiment is considered abandoned.

Public registration always creates a Viewer. Promote users to Analyst or Admin
in Django admin (`/admin/`).

## Authentication

`POST /api/v1/auth/login/` with `{"username", "password"}` returns the user
fields plus `token`.

- Native and web Flutter clients send `Authorization: Token <token>`.
- Browser pages on the same origin may use the session cookie; unsafe methods
  then need `X-CSRFToken`.
- Tokens expire after `AUTH_TOKEN_TTL_HOURS` (default 168). Logging in after
  expiry issues a new one. There is no refresh token.
- Logout deletes the token, which signs the user out on every device.
- Because session authentication is listed first, a missing or expired token
  is answered with `403`, not `401`. This keeps the Week 1 behaviour.

## API

Swagger UI: `/api/v1/docs/`. Schema: `/api/v1/schema/` and `docs/openapi.yaml`.

| Area | Endpoints |
|---|---|
| auth | `register/`, `login/`, `logout/`, `me/` |
| networks | CRUD, `{id}/traffic/?start&end&window&dataset` |
| datasets | CRUD, `upload/`, `{id}/upload/`, `generate-synthetic/`, `{id}/generate-synthetic/`, `cesnet-sources/`, `{id}/import-cesnet/`, `{id}/statistics/` |

### Synthetic generation on existing networks

`POST /api/v1/datasets/generate-synthetic/` creates a synthetic dataset and fills it with traffic for
**existing, active** networks. It never creates networks. Synchronous, bounded by `MAX_SYNTHETIC_ROWS`.

```json
{"name": "Network Lab 01 - Synthetic Test", "network_ids": [13], "duration_days": 30,
 "aggregation_interval_seconds": 300, "random_seed": 42, "include_traffic_spikes": true}
```

- `number_of_networks` / `network_count` was removed; sending it returns 400 (it used to create `synthetic-net-N`).
- Window is `[end - duration_days, end)`; `end` defaults to now floored to the interval, so 30 days at 300 s
  gives 8,640 records per network. `row_count` is the total across all networks.
- Each network's stream uses a SHA-256 derived seed from `random_seed` and the network id (reproducible, order independent).
- Errors: 400 `network_not_found`, `network_inactive`, `aggregation_interval_mismatch`; 409 `dataset_network_data_exists`
  (from `{id}/generate-synthetic/` when the dataset already has records for that network; nothing is deleted); 403 for Viewer.
- Response: `dataset_id`, `status`, `networks[{id,name,records_created}]`, `total_records_created`, `total_records`,
  `duration_days`, `aggregation_interval_seconds`, `random_seed`, `include_traffic_spikes`, `start`, `end`, `dataset`.
| experiments | list, create, detail, `{id}/results/`, `{id}/models/`, `{id}/evaluation/` |
| predictions | list, detail, `forecast/`, `compare/` |
| alerts | list, detail, `{id}/acknowledge/`, `{id}/resolve/` |
| dashboard | `summary/`, `traffic/`, `forecast/`, `model-comparison/`, `recent-alerts/` |

Lists are paginated: `{count, next, previous, results}` with `page` and
`page_size` (maximum 200; traffic 5000).

## Data rules

- Timestamps are ISO 8601 in UTC.
- Traffic is bytes per aggregation interval.
  `Mbps = bytes * 8 / interval_seconds / 1,000,000`.
- A forecast is one interval ahead, so `horizon_minutes` must equal the
  dataset interval.
- A forecast uses the latest observation, or `forecast_origin` if given, and
  only data at or before it. Missing intervals are not interpolated.
- Actual values are filled from the same dataset the model was trained on.

### Uploads

CSV, UTF-8, at most 50 MB, imported by the worker. Required columns:
`timestamp,network,bytes_in,bytes_out`; optional `packets,flows`.

### CESNET-TimeSeries24

Place files under `CESNET_SOURCE_ROOT` (default `cesnet_data/`) or attach a CSV
to the dataset. The importer accepts the native layout
(`id_time, n_bytes, dir_ratio_bytes, n_packets, n_flows`), taking the entity
from the file name and timestamps from a `times_*.csv` lookup table.
`dir_ratio_bytes` is the outgoing share, so
`bytes_out = n_bytes * dir_ratio_bytes`.

The lookup table names `times_10_minutes.csv`, `times_1_hour.csv` and
`times_1_day.csv` with columns `id_time,time` are assumptions. Check them
against your download; a different table can be passed as `times_path`.

### Alerts

- `critical` when predicted Mbps reaches the network capacity, `warning` from
  `ALERT_WARNING_FRACTION` (0.8) of it. No capacity means no alert.
- One alert per network and target time. An unresolved warning is escalated if
  a later forecast for that time is critical.
- `open -> acknowledged -> resolved`, or `open -> resolved`. Other transitions
  return `409`.

## Tests

```bash
python manage.py test
python manage.py makemigrations --check --dry-run
python manage.py spectacular --validate --fail-on-warn --file docs/openapi.yaml
```

End-to-end check against a running server and worker (creates real records):

```bash
python scripts/smoke_test.py --username <admin> --password <password>
```

## Backup and restore

```bash
docker compose exec postgres pg_dump -U <user> <db> > backup.sql
docker compose exec -T postgres psql -U <user> <db> < backup.sql
```

Also back up `media/` (uploads) and `ml_artifacts/` (models). Restore into an
empty database and run the smoke test to verify.

## ML pipeline

Features: current value, lags 1/2/3/6, rolling mean 3/6, rolling standard
deviation 6, lagged packets and flows when present, and cyclic hour and weekday
encodings. Chronological 70/15/15 split without shuffling. Linear Regression,
Random Forest and Gradient Boosting are trained with fixed parameters and
compared with a persistence baseline on the same rows. R2 is `null` when it is
undefined. At least 74 observations are required.
