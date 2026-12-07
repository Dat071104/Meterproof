"""Static validation of Prometheus alert rules and Grafana provisioning (F8/G10/G16)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_prometheus_alerts_use_bounded_windows_not_cumulative_dlq() -> None:
    alerts_text = (ROOT / "infra/observability/prometheus/alerts.yml").read_text(encoding="utf-8")
    required_alerts = (
        "MeterproofExporterDown",
        "MeterproofSourceUnavailable",
        "MeterproofSlotWalPressure",
        "MeterproofConnectUnavailable",
        "MeterproofKafkaConsumerLag",
        "MeterproofFlinkCheckpointAgeHigh",
        "MeterproofDlqArrivalRate",
        "MeterproofReportVersionConflicts",
        "MeterproofApi5xxRate",
        "MeterproofApi429Rate",
    )
    for name in required_alerts:
        assert f"alert: {name}" in alerts_text

    # F05: dependent alerts must gate on source availability
    assert "meterproof_postgres_available == 1" in alerts_text
    assert "meterproof_kafka_available == 1" in alerts_text
    assert "meterproof_flink_available == 1" in alerts_text

    # G10: append-only incident counters must use bounded increase/rate, never cumulative > 0.
    assert "increase(meterproof_dlq_events_total" in alerts_text
    assert "increase(meterproof_report_version_conflicts_total" in alerts_text
    assert "meterproof_dlq_events_total > 0" not in alerts_text
    assert "meterproof_report_version_conflicts_total > 0" not in alerts_text


def test_grafana_dashboard_is_valid_json_and_references_prometheus_uid() -> None:
    dash_path = ROOT / "infra/observability/grafana/dashboards/meterproof_p6_overview.json"
    dash = json.loads(dash_path.read_text(encoding="utf-8"))
    assert dash["uid"] == "meterproof-p6-overview"
    assert len(dash["panels"]) >= 6
    ds_text = (
        ROOT / "infra/observability/grafana/provisioning/datasources/prometheus.yml"
    ).read_text(encoding="utf-8")
    assert "uid: meterproof-prometheus" in ds_text


def test_compose_and_pin_digests_are_64_hex_and_demo_obs_mounts_match() -> None:
    import re

    pinned_files = (
        "infra/compose/compose.yaml",
        "infra/compose/compose.p6-demo.yaml",
        "infra/compose/compose.p6-drill.yaml",
        "tools/meterproof/p6_phase3_drills.py",
        "docs/architecture/TOOLCHAIN_PINS.md",
    )
    for rel in pinned_files:
        text = (ROOT / rel).read_text(encoding="utf-8")
        # Every concrete image@sha256:... pin (not the generic template `@sha256:digest`) must be 64 hex chars.
        for digest in re.findall(r"@sha256:([0-9a-f]+)\b", text):
            if digest == "d":
                continue
            assert len(digest) == 64, f"Non-64-hex sha256 digest in {rel}: {digest!r}"

    demo_compose = (ROOT / "infra/compose/compose.p6-demo.yaml").read_text(encoding="utf-8")
    assert "prometheus.demo.yml:/etc/prometheus/prometheus.yml:ro" in demo_compose
    assert "provisioning/datasources:/etc/grafana/provisioning/datasources:ro" in demo_compose
    assert (
        "provisioning/dashboards/dashboards.yml:/etc/grafana/provisioning/dashboards/dashboards.yml:ro"
        in demo_compose
    )
    assert "dashboards:/etc/grafana/provisioning/dashboards/json:ro" in demo_compose
    assert ":/etc/grafana/provisioning:ro" not in demo_compose
    assert "METERPROOF_VERIFICATION_API_HOST:" in demo_compose
    assert "METERPROOF_VERIFICATION_METRICS_PORT:" in demo_compose

    demo_prom = (ROOT / "infra/observability/prometheus/prometheus.demo.yml").read_text(
        encoding="utf-8"
    )
    assert "verify-api:9101" in demo_prom
    assert "host.docker.internal" not in demo_prom
