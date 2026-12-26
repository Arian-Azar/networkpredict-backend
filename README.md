# NetworkPredict AI — Backend

**Intelligent Network Traffic Forecasting & Capacity Analytics Platform**

A modular Django REST Framework backend powered by Machine Learning, designed to analyze network traffic, forecast future bandwidth utilization, evaluate regression models, and detect potential network capacity issues before they happen.

<p align="center">
  <strong>Django · Django REST Framework · PostgreSQL · Scikit-learn · Docker</strong>
</p>

---

## Overview

NetworkPredict AI is a network traffic forecasting and capacity management platform that combines network monitoring data with machine learning techniques to predict future traffic patterns.

The backend provides a RESTful API for managing networks and datasets, importing real-world traffic data, generating synthetic traffic, training and evaluating machine learning models, producing forecasts, and detecting capacity-related alerts.

The system follows a **Modular Monolith Architecture**, keeping business logic organized into independent Django applications while maintaining a unified backend and database.

### Key Objectives

- Forecast future network traffic using regression algorithms.
- Compare multiple machine learning models under a consistent evaluation protocol.
- Identify potential bandwidth saturation before it occurs.
- Support both synthetic and real-world network traffic datasets.
- Provide structured APIs for frontend applications and external clients.
- Support reproducible machine learning experiments.

---

## Features

| Feature | Description |
|---|---|
| Network Management | Create, update, retrieve, and manage network resources. |
| Dataset Management | Upload, import, and manage network traffic datasets. |
| Synthetic Data Generation | Generate reproducible traffic data for existing networks. |
| CESNET Integration | Import real-world CESNET-TimeSeries24 traffic data. |
| ML Experiments | Train and evaluate multiple regression models. |
| Traffic Forecasting | Predict future network traffic values. |
| Model Comparison | Compare regression algorithms against a persistence baseline. |
| Capacity Monitoring | Detect predicted bandwidth capacity violations. |
| Alert Management | Acknowledge, resolve, and track network alerts. |
| Dashboard Analytics | Provide aggregated traffic, forecast, and model performance data. |
| API Documentation | Interactive Swagger documentation and OpenAPI schema. |

---

## Technology Stack

### Backend
- Python 3.12
- Django
- Django REST Framework
- drf-spectacular

### Database & Infrastructure
- PostgreSQL 16
- Docker
- Docker Compose

### Machine Learning
- Scikit-learn
- NumPy
- Pandas

### API & Authentication
- RESTful API
- Token Authentication
- Django Session Authentication
- Role-Based Access Control

---

## Architecture

NetworkPredict AI uses a modular monolithic architecture.

The backend separates responsibilities into dedicated Django applications, allowing individual components to evolve independently while sharing the same application infrastructure.

### Main Components

| Component | Responsibility |
|---|---|
| Accounts | User management, authentication, and authorization. |
| Networks | Network resource management and traffic access. |
| Datasets | Dataset uploads, synthetic generation, and CESNET imports. |
| ML Pipeline | Feature engineering, model training, and evaluation. |
| Predictions | Traffic forecasting and prediction comparison. |
| Alerts | Capacity monitoring and alert lifecycle management. |
| API v1 | REST API endpoints and application integration. |

### Processing Workflow

```text
Network Traffic Data
        |
        v
Dataset Management
        |
        v
Data Validation & Preprocessing
        |
        v
Feature Engineering
        |
        v
Machine Learning Experiments
        |
        +----------------------+
        |          |           |
        v          v           v
     Linear    Random      Gradient
   Regression  Forest      Boosting
        |          |           |
        +----------+-----------+
                   |
                   v
          Model Evaluation
                   |
                   v
           Traffic Forecast
                   |
                   v
          Capacity Monitoring
                   |
                   v
             Alert System
                   |
                   v
              REST API
```

---

## Machine Learning Pipeline

The platform implements a regression-based forecasting pipeline for network traffic prediction.

### Supported Algorithms

1. **Linear Regression** — A statistical baseline for modeling linear traffic relationships.
2. **Random Forest Regressor** — An ensemble learning algorithm capable of modeling nonlinear patterns.
3. **Gradient Boosting Regressor** — A boosting-based ensemble approach for improving predictive performance.
4. **Persistence Baseline** — Uses the latest available observation as the prediction.

### Feature Engineering

The feature extraction pipeline includes:

- Current traffic value.
- Historical lag features: 1, 2, 3, and 6 intervals.
- Rolling mean features: 3 and 6 intervals.
- Rolling standard deviation: 6 intervals.
- Lagged packet and flow features when available.
- Cyclic hour encoding.
- Cyclic weekday encoding.

### Evaluation Methodology

To avoid temporal data leakage, experiments use chronological splitting without shuffling.

| Dataset Split | Percentage |
|---|---:|
| Training | 70% |
| Validation | 15% |
| Testing | 15% |

All regression algorithms are evaluated using the same experimental protocol and comparable data rows.

Additional evaluation rules:

- Fixed model parameters for reproducibility.
- Persistence baseline included in model comparisons.
- R² is reported as `null` when undefined.
- At least 74 observations are required.
- Training and evaluation preserve chronological ordering.

---

## Data Sources

### 1. Synthetic Network Traffic

The platform can generate synthetic traffic datasets for existing active networks.

Example request:

```json
{
  "name": "Network Lab 01 - Synthetic Test",
  "network_ids": [13],
  "duration_days": 30,
  "aggregation_interval_seconds": 300,
  "random_seed": 42,
  "include_traffic_spikes": true
}
```

Important characteristics:

- Supports multiple existing networks.
- Does not create networks automatically.
- Reproducible traffic generation using deterministic seeds.
- Supports configurable traffic spikes.
- Enforces a maximum generation limit through `MAX_SYNTHETIC_ROWS`.
- Prevents duplicate dataset-network traffic generation.

For a 30-day dataset with a 300-second aggregation interval, the generator produces 8,640 records per network.

### 2. CESNET-TimeSeries24

The backend supports importing real-world network traffic data from the CESNET-TimeSeries24 dataset.

Supported native fields:

- `id_time`
- `n_bytes`
- `dir_ratio_bytes`
- `n_packets`
- `n_flows`

The importer uses timestamp lookup tables and extracts network entities from source filenames.

Outgoing traffic is calculated as:

```python
bytes_out = n_bytes * dir_ratio_bytes
```

Incoming traffic is calculated as:

```python
bytes_in = n_bytes - bytes_out
```

The timestamp lookup tables are configurable through the importer, allowing alternative mappings when required.

---

## API Documentation

The backend exposes a versioned REST API under:

```text
/api/v1/
```

### Interactive Documentation

| Resource | Endpoint |
|---|---|
| Swagger UI | `/api/v1/docs/` |
| OpenAPI Schema | `/api/v1/schema/` |
| OpenAPI YAML | `docs/openapi.yaml` |

### API Modules

| Module | Main Operations |
|---|---|
| Authentication | Register, Login, Logout, Current User |
| Networks | CRUD, Traffic Retrieval |
| Datasets | CRUD, Upload, Import, Synthetic Generation, Statistics |
| Experiments | Create, List, Detail, Results, Models, Evaluation |
| Predictions | List, Detail, Forecast, Compare |
| Alerts | List, Detail, Acknowledge, Resolve |
| Dashboard | Summary, Traffic, Forecast, Model Comparison, Recent Alerts |

### Pagination

List endpoints return paginated responses:

```json
{
  "count": 100,
  "next": null,
  "previous": null,
  "results": []
}
```

Supported pagination parameters:

- `page`
- `page_size`

Maximum page sizes:

- General endpoints: 200
- Traffic endpoint: 5000

---

## Authentication & Authorization

The platform implements token-based authentication alongside Django session authentication.

### Login

```http
POST /api/v1/auth/login/
```

Request:

```json
{
  "username": "admin",
  "password": "your-password"
}
```

The response includes user information and an authentication token.

### Authorization Header

Native and Flutter clients should send:

```http
Authorization: Token YOUR_AUTH_TOKEN
```

Browser clients on the same origin can use Django session authentication and CSRF protection.

### User Roles

The platform supports role-based access:

- **Admin** — Administrative access.
- **Analyst** — Access to analytical and machine learning operations.
- **Viewer** — Restricted read-oriented access.

Public registration always creates a Viewer account.

Users can be promoted through the Django administration panel.

### Token Expiration

- Default token lifetime: 168 hours.
- Configurable through `AUTH_TOKEN_TTL_HOURS`.
- No refresh token is implemented.
- Logging in after token expiration issues a new token.
- Logout invalidates the token across devices.

---

## Network Capacity Alerts

The alert engine evaluates predicted traffic against configured network capacity.

### Alert Levels

| Condition | Alert Level |
|---|---|
| Predicted traffic reaches network capacity | Critical |
| Predicted traffic reaches 80% of capacity | Warning |
| Network capacity is not configured | No alert |

The warning threshold is configurable through:

```env
ALERT_WARNING_FRACTION=0.8
```

### Alert Lifecycle

```text
Open
  |
  +----> Acknowledged
  |          |
  |          v
  +------> Resolved
```

The system supports:

- Alert acknowledgment.
- Alert resolution.
- Critical escalation of unresolved warnings.
- One alert per network and target timestamp.

---

## Data Rules & Forecasting Constraints

- All timestamps use ISO 8601 in UTC.
- Traffic measurements are stored as bytes per aggregation interval.
- Mbps conversion:

```python
mbps = bytes * 8 / interval_seconds / 1_000_000
```

- A forecast represents one aggregation interval ahead.
- `horizon_minutes` must match the dataset aggregation interval.
- Forecasting uses the latest observation or a specified `forecast_origin`.
- Only observations at or before the forecast origin are used.
- Missing intervals are not interpolated.
- Actual values are retrieved from the same dataset used to train the model.

---

## CSV Uploads

The platform supports CSV dataset uploads with the following requirements:

- UTF-8 encoding.
- Maximum file size: 50 MB.
- Background processing through the ML worker.

Required columns:

```text
timestamp,network,bytes_in,bytes_out
```

Optional columns:

```text
packets,flows
```

Uploads remain queued until the worker processes them.

---

## Background Processing

The backend uses a database-backed queue for background processing.

The `run_ml_worker` management command processes queued jobs, including:

- Dataset uploads.
- CESNET imports.
- Machine learning experiments.

Run the worker separately from the Django development server.

Additional options:

```bash
python manage.py run_ml_worker --once
```

Processes available jobs and exits.

```bash
python manage.py run_ml_worker --stale-after 60
```

Controls when a running experiment is considered abandoned.

The earlier command name `run_training_worker` is also retained for compatibility.

---

## Installation & Setup

### Prerequisites

Make sure the following tools are installed:

- Python 3.12
- Git
- Docker
- Docker Compose

### 1. Clone the Repository

```bash
git clone https://github.com/Arian-Azar/networkpredict-backend.git

cd networkpredict-backend
```

### 2. Create a Virtual Environment

**Windows (PowerShell):**

```powershell
python -m venv .venv

.venv\Scripts\Activate.ps1
```

**Linux / macOS:**

```bash
python -m venv .venv

source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Copy the example environment file:

**Windows:**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**

```bash
cp .env.example .env
```

Update `.env` with your local configuration and database credentials.

Never commit real secrets or production credentials.

### 5. Start PostgreSQL

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

### 6. Apply Database Migrations

```bash
python manage.py migrate
```

### 7. Create an Administrator

```bash
python manage.py createsuperuser
```

Superusers receive the Admin role.

---

## Running the Application

Two terminal sessions are required.

### Terminal 1 — Django Development Server

```bash
python manage.py runserver
```

The API will be available at:

```text
http://127.0.0.1:8000/
```

### Terminal 2 — Machine Learning Worker

```bash
python manage.py run_ml_worker
```

The worker is required for processing uploads, CESNET imports, and machine learning experiments.

Without the worker, these operations remain queued.

---

## Django Administration

Access the Django administration interface:

```text
http://127.0.0.1:8000/admin/
```

Use your superuser credentials to manage users, networks, datasets, experiments, and other administrative resources.

## API Testing

Run the automated test suite:

```bash
python manage.py test
```

Check migration consistency:

```bash
python manage.py makemigrations --check --dry-run
```

Validate the OpenAPI schema:

```bash
python manage.py spectacular --validate --fail-on-warn --file docs/openapi.yaml
```

### End-to-End Smoke Test

With the development server and worker running:

```bash
python scripts/smoke_test.py --username <admin> --password <password>
```

This script performs an end-to-end verification and creates real test records.

---

## Backup & Restore

### Database Backup

```bash
docker compose exec postgres pg_dump -U <user> <db> > backup.sql
```

### Database Restore

```bash
docker compose exec -T postgres psql -U <user> <db> < backup.sql
```

Also back up the following directories:

- `media/` — Uploaded datasets and files.
- `ml_artifacts/` — Trained machine learning models and artifacts.

Restore into an empty database and run the smoke test to verify the restored environment.

---

## Project Structure

The backend is organized as a modular Django application.

```text
networkpredict-backend/
│
├── manage.py
├── requirements.txt
├── docker-compose.yml
├── docker-compose.dev.yml
├── .env.example
├── .gitignore
├── README.md
│
├── docs/
│   └── openapi.yaml
│
├── scripts/
│   └── smoke_test.py
│
├── accounts/
├── networks/
├── datasets/
├── ml_pipeline/
├── predictions/
├── alerts/
│
└── networkpredict_backend/
    ├── settings.py
    ├── urls.py
    ├── asgi.py
    └── wsgi.py
```

*Note: The structure above represents the main application organization. Additional modules and configuration files may exist in the repository.*

---

## Configuration Reference

Important environment settings include:

| Variable | Purpose |
|---|---|
| `AUTH_TOKEN_TTL_HOURS` | Authentication token lifetime |
| `ALERT_WARNING_FRACTION` | Warning threshold for network capacity |
| `MAX_SYNTHETIC_ROWS` | Maximum synthetic traffic generation size |
| `CESNET_SOURCE_ROOT` | CESNET dataset source directory |

Use `.env.example` as the authoritative reference for the complete environment configuration.

---

## Frontend Integration

The backend is designed to work with an independent frontend application.

The API can be consumed by:

- React applications.
- Flutter applications.
- Native mobile clients.
- Other HTTP-compatible applications.

Frontend Repository:

[NetworkPredict AI — Frontend](https://github.com/Arian-Azar/networkpredict-frontend)

---

## Future Development

Potential areas for future development include:

- Advanced time-series forecasting models.
- Additional regression and ensemble algorithms.
- Multi-step forecasting strategies.
- Advanced anomaly detection.
- Improved model explainability.
- Production-oriented asynchronous task processing.
- Monitoring and observability integrations.

---

## License

This project is currently maintained as an academic and engineering project.

A formal open-source license can be added when the distribution terms are finalized.

---

## Author

**Arian Azar**

Network Security · Backend Development · Machine Learning

GitHub: [@Arian-Azar](https://github.com/Arian-Azar)

---

<p align="center">
  <strong>NetworkPredict AI</strong>
  <br>
  Intelligent Network Traffic Forecasting & Capacity Analytics
</p>