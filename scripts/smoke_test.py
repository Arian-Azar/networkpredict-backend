"""End-to-end check against a running server and worker. Creates real records."""

import argparse
import json
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


class Api:
    def __init__(self, base_url: str, record: Path | None):
        self.base_url = base_url.rstrip("/") + "/api/v1/"
        self.token = None
        self.record = record

    def call(self, method, path, body=None, expect=(200,), name=None, upload=None):
        headers = {"Accept": "application/json"}
        data = None
        if upload:
            boundary = uuid.uuid4().hex
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            parts = [
                f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
                for key, value in (body or {}).items()
            ]
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{upload[0]}"\r\n'
                f"Content-Type: text/csv\r\n\r\n{upload[1]}\r\n--{boundary}--\r\n"
            )
            data = "".join(parts).encode()
        elif body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if self.token:
            headers["Authorization"] = f"Token {self.token}"
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw = error.code, error.read()
        payload = json.loads(raw) if raw else None
        if status not in expect:
            raise SystemExit(f"FAIL {method} {path}: {status} {payload}")
        print(f"ok   {status} {method} {path}")
        if name and self.record:
            (self.record / f"{name}.json").write_text(json.dumps(payload, indent=2))
        return payload


def wait_for(api, path, done, name=None):
    for _ in range(120):
        item = api.call("GET", path)
        if done(item):
            return api.call("GET", path, name=name)
        time.sleep(1)
    raise SystemExit(f"FAIL timed out waiting for {path}; is the worker running?")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", required=True, help="An Admin or Analyst account.")
    parser.add_argument("--password", required=True)
    parser.add_argument("--record", type=Path, help="Directory for the JSON responses.")
    args = parser.parse_args()
    if args.record:
        args.record.mkdir(parents=True, exist_ok=True)

    api = Api(args.base_url, args.record)
    suffix = uuid.uuid4().hex[:8]
    credentials = {"username": args.username, "password": args.password}
    api.token = api.call("POST", "auth/login/", credentials, name="login")["token"]
    api.call("GET", "auth/me/", name="me")

    network = api.call(
        "POST",
        "networks/",
        {"name": f"smoke-{suffix}", "identifier": "SM-1", "capacity_threshold_mbps": "0.050"},
        expect=(201,),
        name="network",
    )
    api.call("GET", "networks/?ordering=name", name="networks")

    dataset = api.call(
        "POST",
        "datasets/",
        {"name": f"smoke-{suffix}", "source_type": "synthetic", "aggregation_interval_seconds": 3600},
        expect=(201,),
    )
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    api.call(
        "POST",
        f"datasets/{dataset['id']}/generate-synthetic/",
        {
            "network": network["id"],
            "start": (end - timedelta(days=14)).isoformat(),
            "end": end.isoformat(),
            "interval_seconds": 3600,
            "seed": 7,
        },
    )
    api.call("GET", "datasets/", name="datasets")
    api.call("GET", f"datasets/{dataset['id']}/statistics/", name="statistics")
    api.call("GET", f"networks/{network['id']}/traffic/?window=24h&dataset=latest", name="traffic")

    uploaded = api.call(
        "POST",
        "datasets/upload/",
        {"name": f"upload-{suffix}", "aggregation_interval_seconds": 3600},
        expect=(201,),
        upload=("u.csv", f"timestamp,network,bytes_in,bytes_out\n2026-01-01T00:00:00Z,up-{suffix},1,2\n"),
    )
    wait_for(api, f"datasets/{uploaded['id']}/", lambda item: not item["import_queued"], name="dataset")

    experiment = api.call(
        "POST",
        "experiments/",
        {"dataset": dataset["id"], "network": network["id"], "random_seed": 42},
        expect=(201,),
    )
    experiment = wait_for(
        api,
        f"experiments/{experiment['id']}/",
        lambda item: item["status"] in ("completed", "failed"),
        name="experiment",
    )
    if experiment["status"] != "completed":
        raise SystemExit(f"FAIL training: {experiment['failure_reason']}")
    assert len(experiment["artifacts"]) == 3
    api.call("GET", "experiments/", name="experiments")
    api.call("GET", f"experiments/{experiment['id']}/results/", name="results")
    models = api.call("GET", f"experiments/{experiment['id']}/models/", name="models")

    body = {"model_artifact": models[0]["id"], "network": network["id"], "horizon_minutes": 60}
    api.call("POST", "predictions/forecast/", body, expect=(201,), name="forecast")
    past = {**body, "forecast_origin": (end - timedelta(days=2)).isoformat()}
    api.call("POST", "predictions/forecast/", past, expect=(201,))
    api.call("GET", "predictions/", name="predictions")
    api.call("GET", "predictions/compare/", name="compare")

    alerts = api.call("GET", f"alerts/?network={network['id']}", name="alerts")
    assert alerts["results"], "no alert was raised"
    alert_id = alerts["results"][0]["id"]
    api.call("POST", f"alerts/{alert_id}/acknowledge/", name="alert_acknowledged")
    api.call("POST", f"alerts/{alert_id}/resolve/", name="alert")

    for part in ("summary", "traffic", "forecast", "model-comparison", "recent-alerts"):
        name = "dashboard_" + part.replace("-", "_")
        api.call("GET", f"dashboard/{part}/?network={network['id']}", name=name)

    api.call("POST", "auth/logout/", expect=(204,))
    api.call("GET", "auth/me/", expect=(401, 403))
    print("Smoke test passed.")


if __name__ == "__main__":
    main()
