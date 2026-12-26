"""
Synthetic network traffic generator.

Produces a reproducible (seed-controlled) time series of traffic
observations with daily/weekly seasonality, business-hour peaks, low-traffic
overnight periods, random fluctuation, and controlled spikes (Section 4/10
of the proposal).

This module is intentionally independent of Django: it takes plain
parameters and datetimes and returns plain dicts, so it can be unit-tested
and reused without a database or a request. The caller (a view or a
management command) is responsible for turning the returned dicts into
TrafficRecord rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np


@dataclass(frozen=True)
class GeneratorConfig:
    base_bytes_per_interval: float = 50_000_000.0  # overnight-floor traffic level
    business_hours: tuple[int, int] = (9, 18)
    business_hour_multiplier: float = 6.0
    weekend_multiplier: float = 0.4
    noise_std_fraction: float = 0.08
    spike_probability: float = 0.01
    spike_multiplier_range: tuple[float, float] = (2.0, 5.0)
    bytes_per_packet: float = 850.0
    flow_to_packet_ratio: float = 0.02


def _seasonal_multiplier(timestamp: datetime, config: GeneratorConfig) -> float:
    """Combines a daily business-hour curve with a weekday/weekend factor."""
    hour = timestamp.hour + timestamp.minute / 60.0
    start_hour, end_hour = config.business_hours

    if start_hour <= hour < end_hour:
        # Smooth rise and fall within the business-hour window, peaking at
        # its midpoint rather than stepping abruptly up and down.
        midpoint = (start_hour + end_hour) / 2.0
        half_width = (end_hour - start_hour) / 2.0
        distance_from_peak = abs(hour - midpoint) / half_width
        daily_factor = 1.0 + (config.business_hour_multiplier - 1.0) * (1.0 - distance_from_peak)
    else:
        daily_factor = 1.0  # overnight / low-traffic floor

    is_weekend = timestamp.weekday() >= 5  # Saturday/Sunday
    weekly_factor = config.weekend_multiplier if is_weekend else 1.0

    return daily_factor * weekly_factor


def generate_synthetic_traffic(
    start: datetime,
    end: datetime,
    interval_seconds: int,
    seed: int,
    config: GeneratorConfig | None = None,
) -> list[dict]:
    """
    Generate traffic observations for [start, end) at a fixed interval.

    Returns a list of dicts with keys: timestamp, bytes_in, bytes_out,
    packets, flows. Does not touch the database or require Django to be
    configured.
    """
    if end <= start:
        raise ValueError("end must be after start")
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be positive")

    config = config or GeneratorConfig()
    rng = np.random.default_rng(seed)

    records: list[dict] = []
    current = start
    step = timedelta(seconds=interval_seconds)

    while current < end:
        seasonal = _seasonal_multiplier(current, config)
        expected_bytes = config.base_bytes_per_interval * seasonal

        noise = rng.normal(loc=1.0, scale=config.noise_std_fraction)
        is_spike = rng.random() < config.spike_probability
        spike_factor = (
            rng.uniform(*config.spike_multiplier_range) if is_spike else 1.0
        )

        total_bytes = max(0.0, expected_bytes * noise * spike_factor)
        bytes_in = total_bytes * rng.uniform(0.45, 0.55)
        bytes_out = total_bytes - bytes_in

        packets = total_bytes / config.bytes_per_packet
        flows = packets * config.flow_to_packet_ratio

        records.append(
            {
                "timestamp": current,
                "bytes_in": int(round(bytes_in)),
                "bytes_out": int(round(bytes_out)),
                "packets": int(round(packets)),
                "flows": int(round(flows)),
            }
        )
        current += step

    return records
