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
