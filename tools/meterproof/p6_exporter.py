"""Least-privilege operator Prometheus text exporter for METERPROOF P6.2 (F7/G9)."""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

from core.observability.metrics import (
    MetricSample,
    PrometheusMetricFamily,
    read_stale_publication_conflicts,
    render_prometheus_text,
    snapshot_to_prometheus_families,
)
from tools.meterproof.p6_wal_deadline import connect_deadline

METRICS_ROLE = "meterproof_metrics"
METRICS_SCHEMA = "meterproof_obs"
METRICS_ROLE_COMMENT = "meterproof:managed_role:p6_metrics:v1"


class MetricsRoleCollisionError(RuntimeError):
    """Refused unowned or unsafe collision on the meterproof_metrics role."""


def _normalize_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def ensure_metrics_role(
    admin_dsn: str,
    *,
    password: str,
    deadline: float | None = None,
) -> str:
    """Create/update least-privilege operator metrics role and aggregate-only views."""
    if not password or len(password) < 12:
        raise ValueError("metrics password must be at least 12 characters")
    dsn = _normalize_dsn(admin_dsn)
    dbname = str(conninfo_to_dict(dsn).get("dbname") or "meterproof")
    connection = (
        psycopg.connect(dsn) if deadline is None else connect_deadline(dsn, deadline=deadline)
    )
    with connection as conn, conn.transaction():
        role = conn.execute(
            "SELECT oid, rolsuper, rolinherit, rolcreaterole, rolcreatedb, "
            "rolcanlogin, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = %s",
            (METRICS_ROLE,),
        ).fetchone()
        if role is None:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(METRICS_ROLE), sql.Literal(password))
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE {} IS {}").format(
                    sql.Identifier(METRICS_ROLE),
                    sql.Literal(METRICS_ROLE_COMMENT),
                )
            )
        else:
            (
                role_oid,
                rolsuper,
                _rolinherit,
                rolcreaterole,
                rolcreatedb,
                _rolcanlogin,
                rolreplication,
                rolbypassrls,
            ) = role
            desc_row = conn.execute(
                "SELECT shobj_description(%s, 'pg_authid')",
                (role_oid,),
            ).fetchone()
            comment = desc_row[0] if desc_row else None
            if comment != METRICS_ROLE_COMMENT:
                raise MetricsRoleCollisionError(
                    f"refusing unowned or unmarked role collision for {METRICS_ROLE}"
                )
            if rolsuper or rolcreaterole or rolcreatedb or rolreplication or rolbypassrls:
                raise MetricsRoleCollisionError(
                    f"unsafe existing role attributes for {METRICS_ROLE}"
                )
            memberships = conn.execute(
                "SELECT r.rolname, m_role.rolname "
                "FROM pg_auth_members m "
                "JOIN pg_roles r ON r.oid = m.roleid "
                "JOIN pg_roles m_role ON m_role.oid = m.member "
                "WHERE m.member = %s OR m.roleid = %s",
                (role_oid, role_oid),
            ).fetchall()
            for granted_role, member_role in memberships:
                if not (granted_role == "pg_read_all_stats" and member_role == METRICS_ROLE):
                    raise MetricsRoleCollisionError(
                        f"{METRICS_ROLE} has unexpected role membership: {member_role} in {granted_role}"
                    )
            owned = conn.execute(
                "SELECT 1 FROM pg_database WHERE datdba = %s "
                "UNION ALL SELECT 1 FROM pg_namespace WHERE nspowner = %s "
                "UNION ALL SELECT 1 FROM pg_class WHERE relowner = %s "
                "UNION ALL SELECT 1 FROM pg_proc WHERE proowner = %s "
                "UNION ALL SELECT 1 FROM pg_type WHERE typowner = %s",
                (role_oid, role_oid, role_oid, role_oid, role_oid),
            ).fetchone()
            if owned is not None:
                raise MetricsRoleCollisionError(f"{METRICS_ROLE} owns unexpected database objects")
            def_acls = conn.execute(
                "SELECT 1 FROM pg_default_acl da "
                "WHERE da.defaclrole = %s "
                "OR EXISTS (SELECT 1 FROM aclexplode(da.defaclacl) a WHERE a.grantee = %s)",
                (role_oid, role_oid),
            ).fetchone()
            if def_acls is not None:
                raise MetricsRoleCollisionError(f"{METRICS_ROLE} has unexpected default privileges")
            bad_acl = conn.execute(
                "SELECT 'db:' || d.datname || ':' || a.privilege_type "
                "FROM pg_database d, aclexplode(d.datacl) a "
                "WHERE d.datacl IS NOT NULL AND a.grantee = %s "
                "AND NOT (d.datname = current_database() AND a.privilege_type = 'CONNECT') "
                "UNION ALL "
                "SELECT 'schema:' || n.nspname || ':' || a.privilege_type "
                "FROM pg_namespace n, aclexplode(n.nspacl) a "
                "WHERE n.nspacl IS NOT NULL AND a.grantee = %s "
                "AND NOT (n.nspname = %s AND a.privilege_type = 'USAGE') "
                "UNION ALL "
                "SELECT 'rel:' || n.nspname || '.' || c.relname || ':' || a.privilege_type "
                "FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace, "
                "aclexplode(c.relacl) a "
                "WHERE c.relacl IS NOT NULL AND a.grantee = %s "
                "AND NOT (n.nspname = %s AND c.relkind = 'v' AND a.privilege_type = 'SELECT') "
                "UNION ALL "
                "SELECT 'attr:' || a.privilege_type FROM pg_attribute att, aclexplode(att.attacl) a "
                "WHERE att.attacl IS NOT NULL AND a.grantee = %s "
                "UNION ALL "
                "SELECT 'proc:' || p.proname FROM pg_proc p, aclexplode(p.proacl) a "
                "WHERE p.proacl IS NOT NULL AND a.grantee = %s "
                "UNION ALL "
                "SELECT 'type:' || t.typname FROM pg_type t, aclexplode(t.typacl) a "
                "WHERE t.typacl IS NOT NULL AND a.grantee = %s "
                "LIMIT 1",
                (
                    role_oid,
                    role_oid,
                    METRICS_SCHEMA,
                    role_oid,
                    METRICS_SCHEMA,
                    role_oid,
                    role_oid,
                    role_oid,
                ),
            ).fetchone()
            if bad_acl is not None:
                raise MetricsRoleCollisionError(
                    f"{METRICS_ROLE} has unexpected pre-existing privileges: {bad_acl[0]}"
                )
            conn.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN PASSWORD {} "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(METRICS_ROLE), sql.Literal(password))
            )
        conn.execute(sql.SQL("GRANT pg_read_all_stats TO {}").format(sql.Identifier(METRICS_ROLE)))
        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(dbname), sql.Identifier(METRICS_ROLE)
            )
        )

        # Aggregate-only operator metrics views (no raw payloads, prompts, or receipt rows).
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {METRICS_SCHEMA};")
        conn.execute(f"REVOKE ALL ON SCHEMA {METRICS_SCHEMA} FROM PUBLIC;")
        conn.execute(
            f"""
CREATE OR REPLACE VIEW {METRICS_SCHEMA}.v_outbox_backlog AS
SELECT status, count(*)::bigint AS row_count
  FROM meterproof.outbox_events
 GROUP BY status;

CREATE OR REPLACE VIEW {METRICS_SCHEMA}.v_dlq_counts AS
SELECT reason_code, count(*)::bigint AS row_count
  FROM meterproof_stream.stream_dead_letters
 GROUP BY reason_code;

CREATE OR REPLACE VIEW {METRICS_SCHEMA}.v_sink_activity AS
SELECT
    (SELECT count(*)::bigint FROM meterproof_stream.sink_commit_receipts) AS sink_commit_count,
    (SELECT count(*)::bigint FROM meterproof_stream.stream_candidates) AS stream_candidate_count;

CREATE OR REPLACE VIEW {METRICS_SCHEMA}.v_raw_redeliveries AS
SELECT disposition, count(*)::bigint AS row_count
  FROM meterproof_stream.raw_delivery_audit
 GROUP BY disposition;
"""
        )
        conn.execute(
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(
                sql.Identifier(METRICS_SCHEMA)
            )
        )
        conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                sql.Identifier(METRICS_SCHEMA), sql.Identifier(METRICS_ROLE)
            )
        )
        conn.execute(
            sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(
                sql.Identifier(METRICS_SCHEMA), sql.Identifier(METRICS_ROLE)
            )
        )

    parts = conninfo_to_dict(dsn)
    parts["user"] = METRICS_ROLE
    parts["password"] = password
    return make_conninfo("", **{k: str(v) for k, v in parts.items() if v is not None})


def drop_metrics_role(admin_dsn: str) -> None:
    """Revoke ephemeral P6.2 grants and drop meterproof_metrics only if owned by meterproof."""
    dsn = _normalize_dsn(admin_dsn)
    with psycopg.connect(dsn) as conn, conn.transaction():
        row = conn.execute(
            "SELECT oid, pg_catalog.shobj_description(oid, 'pg_authid') "
            "FROM pg_roles WHERE rolname = %s",
            (METRICS_ROLE,),
        ).fetchone()
        if row is None:
            return
        if row[1] != METRICS_ROLE_COMMENT:
            raise MetricsRoleCollisionError(
                f"refusing to drop existing role {METRICS_ROLE}: missing managed comment"
            )
        db_row = conn.execute("SELECT current_database()").fetchone()
        if db_row is not None:
            conn.execute(
                sql.SQL("REVOKE ALL PRIVILEGES ON DATABASE {} FROM {}").format(
                    sql.Identifier(str(db_row[0])), sql.Identifier(METRICS_ROLE)
                )
            )
        conn.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA {} FROM {}").format(
                sql.Identifier(METRICS_SCHEMA), sql.Identifier(METRICS_ROLE)
            )
        )
        conn.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA {} FROM {}").format(
                sql.Identifier(METRICS_SCHEMA), sql.Identifier(METRICS_ROLE)
            )
        )
        conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(METRICS_ROLE)))


def _http_get_json(url: str, *, timeout: float = 2.5) -> tuple[int | None, Any]:
    req = Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else None)
    except HTTPError as err:
        return err.code, None
    except (URLError, OSError, TimeoutError, json.JSONDecodeError):
        return None, None


def _http_get_text(url: str, *, timeout: float = 2.0) -> str | None:
    req = Request(url, headers={"Accept": "text/plain"}, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return resp.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError, OSError, TimeoutError):
        return None


def _run_kafka_cli(
    kafka_container: str,
    args: Sequence[str],
    *,
    timeout: float = 4.0,
) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["docker", "exec", kafka_container, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode, proc.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def parse_kafka_offsets_output(raw: str) -> list[tuple[str, int, int]]:
    """Parse kafka-get-offsets.sh output lines into (topic, partition, offset)."""
    rows: list[tuple[str, int, int]] = []
    for line in raw.splitlines():
        parts = line.strip().split(":")
        if len(parts) != 3:
            continue
        topic, part_s, off_s = parts
        try:
            rows.append((topic, int(part_s), int(off_s)))
        except ValueError:
            continue
    return rows


def parse_kafka_consumer_group_output(raw: str) -> list[dict[str, Any]]:
    """Parse kafka-consumer-groups.sh --describe output; unknown lag stays None, never 0."""
    entries: list[dict[str, Any]] = []
    for line in raw.splitlines():
        cols = line.split()
        if len(cols) < 6 or cols[0] in {"GROUP", "Consumer"}:
            continue
        group, topic, part_s, cur_s, end_s, lag_s = cols[:6]
        try:
            partition = int(part_s)
        except ValueError:
            continue
        lag: int | None
        try:
            lag = int(lag_s)
        except ValueError:
            lag = None
        entries.append(
            {
                "group": group,
                "topic": topic,
                "partition": partition,
                "current_offset": int(cur_s) if cur_s.isdigit() else None,
                "log_end_offset": int(end_s) if end_s.isdigit() else None,
                "lag": lag,
            }
        )
    return entries


_VERTEX_SUBTASK_METRICS: tuple[str, ...] = (
    "backPressuredTimeMsPerSecond",
    "hardBackPressuredTimeMsPerSecond",
    "softBackPressuredTimeMsPerSecond",
    "busyTimeMsPerSecond",
    "idleTimeMsPerSecond",
)


def _coerce_metric_value(raw_value: Any) -> float | None:
    if isinstance(raw_value, bool):
        return None
    if not isinstance(raw_value, int | float | str):
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _parse_vertex_subtask_metrics(payload: Sequence[Any]) -> dict[str, float]:
    """Parse Flink vertex metrics REST (subtask list or per-metric aggregate list)."""
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    direct: dict[str, float] = {}
    for item in payload:
        if not isinstance(item, Mapping):
            continue
        metrics = item.get("metrics")
        if isinstance(metrics, Mapping):
            for metric_name in _VERTEX_SUBTASK_METRICS:
                if metric_name not in metrics:
                    continue
                entry = metrics[metric_name]
                raw_value = entry.get("value") if isinstance(entry, Mapping) else entry
                value = _coerce_metric_value(raw_value)
                if value is None:
                    continue
                totals[metric_name] = totals.get(metric_name, 0.0) + value
                counts[metric_name] = counts.get(metric_name, 0) + 1
            continue
        metric_id = item.get("id")
        if isinstance(metric_id, str) and metric_id in _VERTEX_SUBTASK_METRICS:
            raw_aggregate = item["avg"] if "avg" in item else item.get("value")
            value = _coerce_metric_value(raw_aggregate)
            if value is not None:
                direct[metric_id] = value
    averaged = {name: totals[name] / counts[name] for name in totals if counts.get(name, 0) > 0}
    averaged.update(direct)
    if "backPressuredTimeMsPerSecond" not in averaged:
        split_parts = [
            averaged[key]
            for key in (
                "hardBackPressuredTimeMsPerSecond",
                "softBackPressuredTimeMsPerSecond",
            )
            if key in averaged
        ]
        if split_parts:
            averaged["backPressuredTimeMsPerSecond"] = sum(split_parts)
    return averaged


def collect_metrics_families(
    *,
    pg_dsn: str | None = None,
    connect_url: str | None = None,
    connector_name: str = "meterproof-outbox-connector",
    slot_names: Sequence[str] = ("meterproof_outbox_slot",),
    flink_url: str | None = None,
    kafka_container: str | None = None,
    kafka_topics: Sequence[str] = (
        "meterproof.app.events.v1",
        "meterproof.provider.observations.v1",
        "meterproof.invoice.observations.v1",
    ),
    kafka_groups: Sequence[str] = (),
    api_state_files: Mapping[str, Path] | None = None,
    api_metrics_urls: Mapping[str, str] | None = None,
    conflict_state_file: Path | None = None,
    now_epoch: float | None = None,
) -> tuple[list[PrometheusMetricFamily], list[str]]:
    """Collect bounded operator metrics across Postgres, Connect, Kafka, Flink, and APIs."""
    start = time.monotonic()
    wall_now = time.time() if now_epoch is None else now_epoch
    families: list[PrometheusMetricFamily] = []
    unavailable_items: list[tuple[str, str]] = []
    passthrough_blocks: list[str] = []

    # 1. PostgreSQL metrics (using least-privilege meterproof_metrics DSN when provided)
    pg_available: bool | None = None
    outbox_samples: list[MetricSample] = []
    slot_wal_samples: list[MetricSample] = []
    slot_avail_samples: list[MetricSample] = []
    slot_flush_lag_samples: list[MetricSample] = []
    dlq_samples: list[MetricSample] = []
    sink_commit_samples: list[MetricSample] = []
    redelivery_samples: list[MetricSample] = []

    if pg_dsn:
        try:
            with psycopg.connect(
                _normalize_dsn(pg_dsn), connect_timeout=3, row_factory=dict_row
            ) as conn:
                for row in conn.execute(
                    f"SELECT status, row_count FROM {METRICS_SCHEMA}.v_outbox_backlog"
                ).fetchall():
                    outbox_samples.append(
                        MetricSample(
                            "meterproof_pg_outbox_events",
                            {"status": str(row["status"])},
                            int(row["row_count"]),
                        )
                    )
                dlq_rows = conn.execute(
                    f"SELECT reason_code, row_count FROM {METRICS_SCHEMA}.v_dlq_counts"
                ).fetchall()
                dlq_total = sum(int(row["row_count"]) for row in dlq_rows)
                dlq_samples.append(
                    MetricSample("meterproof_dlq_events_total", {"reason_code": "ALL"}, dlq_total)
                )
                for row in dlq_rows:
                    dlq_samples.append(
                        MetricSample(
                            "meterproof_dlq_events_total",
                            {"reason_code": str(row["reason_code"])},
                            int(row["row_count"]),
                        )
                    )
                sink_row = conn.execute(
                    f"SELECT sink_commit_count FROM {METRICS_SCHEMA}.v_sink_activity"
                ).fetchone()
                if sink_row is not None:
                    sink_commit_samples.append(
                        MetricSample(
                            "meterproof_sink_commit_receipts_total",
                            {},
                            int(sink_row["sink_commit_count"]),
                        )
                    )
                for row in conn.execute(
                    f"SELECT disposition, row_count FROM {METRICS_SCHEMA}.v_raw_redeliveries"
                ).fetchall():
                    redelivery_samples.append(
                        MetricSample(
                            "meterproof_sink_redelivery_events_total",
                            {"disposition": str(row["disposition"])},
                            int(row["row_count"]),
                        )
                    )
                slots = conn.execute(
                    "SELECT slot_name, active, wal_status, "
                    "CASE WHEN restart_lsn IS NULL THEN NULL "
                    "ELSE pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint END AS retained_bytes, "
                    "CASE WHEN confirmed_flush_lsn IS NULL THEN NULL "
                    "ELSE pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)::bigint END AS flush_lag_bytes "
                    "FROM pg_replication_slots"
                ).fetchall()
                by_slot = {str(s["slot_name"]): s for s in slots}
                for target_slot in sorted(set(slot_names) | set(by_slot)):
                    srow = by_slot.get(target_slot)
                    if srow is None:
                        slot_avail_samples.append(
                            MetricSample(
                                "meterproof_pg_replication_slot_available",
                                {"slot_name": target_slot},
                                0,
                            )
                        )
                        unavailable_items.append(("postgres_slot", target_slot))
                        continue
                    slot_avail_samples.append(
                        MetricSample(
                            "meterproof_pg_replication_slot_available",
                            {"slot_name": target_slot},
                            1,
                        )
                    )
                    if srow["retained_bytes"] is not None:
                        slot_wal_samples.append(
                            MetricSample(
                                "meterproof_pg_replication_slot_retained_wal_bytes",
                                {
                                    "slot_name": target_slot,
                                    "active": "true" if srow["active"] else "false",
                                    "wal_status": str(srow["wal_status"] or "unknown"),
                                },
                                int(srow["retained_bytes"]),
                            )
                        )
                    else:
                        unavailable_items.append(("postgres_slot_restart_lsn", target_slot))
                    if srow["flush_lag_bytes"] is not None:
                        slot_flush_lag_samples.append(
                            MetricSample(
                                "meterproof_connect_connector_lsn_lag_bytes",
                                {"connector": connector_name, "slot_name": target_slot},
                                int(srow["flush_lag_bytes"]),
                            )
                        )
            pg_available = True
        except psycopg.Error:
            pg_available = False
            outbox_samples.clear()
            dlq_samples.clear()
            sink_commit_samples.clear()
            redelivery_samples.clear()
            slot_avail_samples.clear()
            slot_wal_samples.clear()
            slot_flush_lag_samples.clear()
            unavailable_items.append(("postgres", "metrics_db"))

    if pg_available is not None:
        families.append(
            PrometheusMetricFamily(
                "meterproof_postgres_available",
                "gauge",
                "1 when PostgreSQL metrics collection succeeded, else 0.",
                [MetricSample("meterproof_postgres_available", {}, 1 if pg_available else 0)],
            )
        )

    if pg_available is True:
        if not outbox_samples:
            outbox_samples = [MetricSample("meterproof_pg_outbox_events", {"status": "PENDING"}, 0)]
        if not redelivery_samples:
            redelivery_samples = [
                MetricSample(
                    "meterproof_sink_redelivery_events_total", {"disposition": "ADMITTED"}, 0
                )
            ]
        families.extend(
            [
                PrometheusMetricFamily(
                    "meterproof_pg_outbox_events",
                    "gauge",
                    "Outbox event row counts grouped by processing status.",
                    outbox_samples,
                ),
                PrometheusMetricFamily(
                    "meterproof_dlq_events_total",
                    "counter",
                    "Append-only dead-letter count grouped by reason_code.",
                    dlq_samples,
                ),
                PrometheusMetricFamily(
                    "meterproof_sink_commit_receipts_total",
                    "counter",
                    "Total persisted JDBC sink commit receipts.",
                    sink_commit_samples,
                ),
                PrometheusMetricFamily(
                    "meterproof_sink_redelivery_events_total",
                    "counter",
                    "Raw delivery audit counts grouped by disposition (recovery/redelivery tracking).",
                    redelivery_samples,
                ),
            ]
        )

    families.extend(
        [
            PrometheusMetricFamily(
                "meterproof_sink_jdbc_internal_retries_applicable",
                "gauge",
                "NOT_APPLICABLE (0): JdbcCandidateSink has no internal retry loop; recovery/redelivery is tracked separately.",
                [MetricSample("meterproof_sink_jdbc_internal_retries_applicable", {}, 0)],
            ),
            PrometheusMetricFamily(
                "meterproof_report_version_conflicts_total",
                "counter",
                "Total StalePublication conflict exceptions observed in operator/service publication wrappers.",
                [
                    MetricSample(
                        "meterproof_report_version_conflicts_total",
                        {},
                        read_stale_publication_conflicts(conflict_state_file),
                    )
                ],
            ),
        ]
    )
    if slot_avail_samples:
        families.append(
            PrometheusMetricFamily(
                "meterproof_pg_replication_slot_available",
                "gauge",
                "1 if the expected PostgreSQL replication slot exists, else 0.",
                slot_avail_samples,
            )
        )
    if slot_wal_samples:
        families.append(
            PrometheusMetricFamily(
                "meterproof_pg_replication_slot_retained_wal_bytes",
                "gauge",
                "Retained WAL bytes per PostgreSQL replication slot (pg_current_wal_lsn - restart_lsn).",
                slot_wal_samples,
            )
        )
    if slot_flush_lag_samples:
        families.append(
            PrometheusMetricFamily(
                "meterproof_connect_connector_lsn_lag_bytes",
                "gauge",
                "Debezium slot confirmed_flush_lsn lag in bytes relative to current WAL LSN.",
                slot_flush_lag_samples,
            )
        )

    # 2. Debezium Connect status
    if connect_url:
        code, payload = _http_get_json(
            f"{connect_url.rstrip('/')}/connectors/{connector_name}/status"
        )
        if code == 200 and isinstance(payload, dict):
            c_state = payload.get("connector", {}).get("state") == "RUNNING"
            families.append(
                PrometheusMetricFamily(
                    "meterproof_connect_available",
                    "gauge",
                    "1 when Debezium Connect reports connector RUNNING.",
                    [
                        MetricSample(
                            "meterproof_connect_available",
                            {"connector": connector_name},
                            1 if c_state else 0,
                        )
                    ],
                )
            )
            task_samples = [
                MetricSample(
                    "meterproof_connect_task_running",
                    {"connector": connector_name, "task_id": str(task.get("id", 0))},
                    1 if task.get("state") == "RUNNING" else 0,
                )
                for task in (payload.get("tasks") or [])
            ]
            if task_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_connect_task_running",
                        "gauge",
                        "1 when Debezium Connect task is RUNNING.",
                        task_samples,
                    )
                )
        else:
            families.append(
                PrometheusMetricFamily(
                    "meterproof_connect_available",
                    "gauge",
                    "1 when Debezium Connect reports connector RUNNING.",
                    [
                        MetricSample(
                            "meterproof_connect_available", {"connector": connector_name}, 0
                        )
                    ],
                )
            )
            unavailable_items.append(("connect", connector_name))

    # 3. Kafka broker / consumer group lag (unavailable stays unavailable, never zero)
    if kafka_container:
        topic_samples: list[MetricSample] = []
        kafka_ok = False
        wanted_topics = set(kafka_topics)
        rc, out = _run_kafka_cli(
            kafka_container,
            [
                "/opt/kafka/bin/kafka-get-offsets.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--time",
                "latest",
            ],
        )
        if rc == 0:
            parsed = [row for row in parse_kafka_offsets_output(out) if row[0] in wanted_topics]
            if parsed:
                kafka_ok = True
            seen_topics = {row[0] for row in parsed}
            for topic in kafka_topics:
                if topic not in seen_topics:
                    unavailable_items.append(("kafka_topic", topic))
            for tname, part, offset in parsed:
                topic_samples.append(
                    MetricSample(
                        "meterproof_kafka_topic_end_offset",
                        {"topic": tname, "partition": str(part)},
                        offset,
                    )
                )
        else:
            for topic in kafka_topics:
                unavailable_items.append(("kafka_topic", topic))
        families.append(
            PrometheusMetricFamily(
                "meterproof_kafka_available",
                "gauge",
                "1 when Kafka broker offset admin command succeeded.",
                [MetricSample("meterproof_kafka_available", {}, 1 if kafka_ok else 0)],
            )
        )
        if topic_samples:
            families.append(
                PrometheusMetricFamily(
                    "meterproof_kafka_topic_end_offset",
                    "gauge",
                    "Kafka partition log-end offset.",
                    topic_samples,
                )
            )
        lag_samples: list[MetricSample] = []
        for group in kafka_groups:
            rc, out = _run_kafka_cli(
                kafka_container,
                [
                    "/opt/kafka/bin/kafka-consumer-groups.sh",
                    "--bootstrap-server",
                    "kafka:9092",
                    "--describe",
                    "--group",
                    group,
                ],
            )
            if rc != 0:
                unavailable_items.append(("kafka_group", group))
                continue
            rows = parse_kafka_consumer_group_output(out)
            if not rows:
                unavailable_items.append(("kafka_group", group))
                continue
            for entry in rows:
                if entry["lag"] is None:
                    unavailable_items.append(
                        ("kafka_group_lag", f"{group}:{entry['topic']}:{entry['partition']}")
                    )
                else:
                    lag_samples.append(
                        MetricSample(
                            "meterproof_kafka_consumer_group_lag",
                            {
                                "group": entry["group"],
                                "topic": entry["topic"],
                                "partition": str(entry["partition"]),
                            },
                            int(entry["lag"]),
                        )
                    )
        if lag_samples:
            families.append(
                PrometheusMetricFamily(
                    "meterproof_kafka_consumer_group_lag",
                    "gauge",
                    "Kafka consumer group partition lag (omitted when unavailable).",
                    lag_samples,
                )
            )

    # 4. Flink REST checkpoint count, duration, last-success age
    if flink_url:
        base_flink = flink_url.rstrip("/")
        code, overview = _http_get_json(f"{base_flink}/jobs/overview")
        if code == 200 and isinstance(overview, dict):
            jobs = overview.get("jobs") or []
            running = sum(1 for j in jobs if j.get("state") == "RUNNING")
            families.append(
                PrometheusMetricFamily(
                    "meterproof_flink_available",
                    "gauge",
                    "1 when Flink REST jobs/overview succeeded.",
                    [MetricSample("meterproof_flink_available", {}, 1)],
                )
            )
            families.append(
                PrometheusMetricFamily(
                    "meterproof_flink_running_jobs",
                    "gauge",
                    "Current RUNNING Flink jobs.",
                    [MetricSample("meterproof_flink_running_jobs", {}, running)],
                )
            )
            cp_count_samples: list[MetricSample] = []
            cp_dur_samples: list[MetricSample] = []
            cp_age_samples: list[MetricSample] = []
            cp_state_samples: list[MetricSample] = []
            cp_persisted_samples: list[MetricSample] = []
            vertex_bp_samples: list[MetricSample] = []
            vertex_busy_samples: list[MetricSample] = []
            vertex_idle_samples: list[MetricSample] = []
            for j in jobs:
                jid = str(j.get("jid", ""))
                if not jid:
                    continue
                cp_code, cp_data = _http_get_json(f"{base_flink}/jobs/{jid}/checkpoints")
                if cp_code != 200 or not isinstance(cp_data, dict):
                    unavailable_items.append(("flink_checkpoints", jid))
                    cp_data = {}
                counts = cp_data.get("counts") or {}
                completed_count = counts.get("completed")
                if isinstance(completed_count, int):
                    cp_count_samples.append(
                        MetricSample(
                            "meterproof_flink_checkpoints_completed_total",
                            {"job_id": jid},
                            completed_count,
                        )
                    )
                latest_completed = (cp_data.get("latest") or {}).get("completed")
                if isinstance(latest_completed, dict):
                    dur = latest_completed.get("end_to_end_duration")
                    if isinstance(dur, int | float) and not isinstance(dur, bool):
                        cp_dur_samples.append(
                            MetricSample(
                                "meterproof_flink_last_checkpoint_duration_ms",
                                {"job_id": jid},
                                float(dur),
                            )
                        )
                    state_size = latest_completed.get("state_size")
                    if isinstance(state_size, int | float) and not isinstance(state_size, bool):
                        cp_state_samples.append(
                            MetricSample(
                                "meterproof_flink_checkpoint_state_size_bytes",
                                {"job_id": jid},
                                float(state_size),
                            )
                        )
                    persisted_data = latest_completed.get("persisted_data")
                    if isinstance(persisted_data, int | float) and not isinstance(
                        persisted_data, bool
                    ):
                        cp_persisted_samples.append(
                            MetricSample(
                                "meterproof_flink_checkpoint_persisted_bytes",
                                {"job_id": jid},
                                float(persisted_data),
                            )
                        )
                    ts_ms = latest_completed.get("latest_ack_timestamp") or latest_completed.get(
                        "trigger_timestamp"
                    )
                    if j.get("state") == "RUNNING" and isinstance(ts_ms, int | float) and ts_ms > 0:
                        age = max(0.0, wall_now - (float(ts_ms) / 1000.0))
                        cp_age_samples.append(
                            MetricSample(
                                "meterproof_flink_last_checkpoint_age_seconds", {"job_id": jid}, age
                            )
                        )
                elif j.get("state") == "RUNNING":
                    unavailable_items.append(("flink_completed_checkpoint", jid))
                if j.get("state") != "RUNNING":
                    continue
                v_code, v_detail = _http_get_json(f"{base_flink}/jobs/{jid}")
                if v_code != 200 or not isinstance(v_detail, dict):
                    unavailable_items.append(("flink_job_vertices", jid))
                    continue
                vertices = v_detail.get("vertices")
                if not isinstance(vertices, list):
                    unavailable_items.append(("flink_job_vertices", jid))
                    continue
                for vertex in vertices:
                    if not isinstance(vertex, dict):
                        continue
                    vid = str(vertex.get("id", ""))
                    if not vid:
                        continue
                    v_code2, v_metrics = _http_get_json(
                        f"{base_flink}/jobs/{jid}/vertices/{vid}/subtasks/metrics"
                        "?get=hardBackPressuredTimeMsPerSecond,"
                        "softBackPressuredTimeMsPerSecond,busyTimeMsPerSecond,"
                        "idleTimeMsPerSecond"
                    )
                    if v_code2 != 200 or not isinstance(v_metrics, list):
                        unavailable_items.append(("flink_vertex_metrics", f"{jid}:{vid}"))
                        continue
                    vertex_parsed = _parse_vertex_subtask_metrics(v_metrics)
                    if not vertex_parsed:
                        unavailable_items.append(("flink_vertex_metrics", f"{jid}:{vid}"))
                        continue
                    labels = {"job_id": jid, "vertex_id": vid}
                    if "backPressuredTimeMsPerSecond" in vertex_parsed:
                        vertex_bp_samples.append(
                            MetricSample(
                                "meterproof_flink_vertex_backpressured_ms_per_second",
                                labels,
                                vertex_parsed["backPressuredTimeMsPerSecond"],
                            )
                        )
                    if "busyTimeMsPerSecond" in vertex_parsed:
                        vertex_busy_samples.append(
                            MetricSample(
                                "meterproof_flink_vertex_busy_ms_per_second",
                                labels,
                                vertex_parsed["busyTimeMsPerSecond"],
                            )
                        )
                    if "idleTimeMsPerSecond" in vertex_parsed:
                        vertex_idle_samples.append(
                            MetricSample(
                                "meterproof_flink_vertex_idle_ms_per_second",
                                labels,
                                vertex_parsed["idleTimeMsPerSecond"],
                            )
                        )
            if cp_count_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_checkpoints_completed_total",
                        "gauge",
                        "Completed Flink checkpoints reported by Flink REST.",
                        cp_count_samples,
                    )
                )
            if cp_dur_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_last_checkpoint_duration_ms",
                        "gauge",
                        "Duration in ms of latest completed Flink checkpoint.",
                        cp_dur_samples,
                    )
                )
            if cp_state_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_checkpoint_state_size_bytes",
                        "gauge",
                        "Bytes of latest completed Flink checkpoint state size reported by REST.",
                        cp_state_samples,
                    )
                )
            if cp_persisted_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_checkpoint_persisted_bytes",
                        "gauge",
                        "Bytes of latest completed Flink checkpoint persisted data reported by REST.",
                        cp_persisted_samples,
                    )
                )
            if cp_age_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_last_checkpoint_age_seconds",
                        "gauge",
                        "Seconds elapsed since latest completed Flink checkpoint.",
                        cp_age_samples,
                    )
                )
            if vertex_bp_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_vertex_backpressured_ms_per_second",
                        "gauge",
                        "Average backPressuredTimeMsPerSecond across subtasks for a Flink vertex.",
                        vertex_bp_samples,
                    )
                )
            if vertex_busy_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_vertex_busy_ms_per_second",
                        "gauge",
                        "Average busyTimeMsPerSecond across subtasks for a Flink vertex.",
                        vertex_busy_samples,
                    )
                )
            if vertex_idle_samples:
                families.append(
                    PrometheusMetricFamily(
                        "meterproof_flink_vertex_idle_ms_per_second",
                        "gauge",
                        "Average idleTimeMsPerSecond across subtasks for a Flink vertex.",
                        vertex_idle_samples,
                    )
                )
        else:
            families.append(
                PrometheusMetricFamily(
                    "meterproof_flink_available",
                    "gauge",
                    "1 when Flink REST jobs/overview succeeded.",
                    [MetricSample("meterproof_flink_available", {}, 0)],
                )
            )
            unavailable_items.append(("flink", base_flink))

    # 5. API metrics from operator state files or internal metrics ports
    for service_name, path in (api_state_files or {}).items():
        if path.is_file():
            try:
                snap = json.loads(path.read_text(encoding="utf-8"))
                families.extend(snapshot_to_prometheus_families(snap))
            except (OSError, json.JSONDecodeError, KeyError):
                unavailable_items.append(("api_metrics_file", service_name))
        else:
            unavailable_items.append(("api_metrics_file", service_name))

    for service_name, url in (api_metrics_urls or {}).items():
        raw_text = _http_get_text(url)
        if raw_text is None:
            unavailable_items.append(("api_metrics_http", service_name))
        else:
            passthrough_blocks.append(raw_text.rstrip() + "\n")

    # 6. Availability & scrape duration
    unavail_samples = [
        MetricSample("meterproof_source_unavailable", {"component": comp, "target": tgt}, 1)
        for comp, tgt in sorted(set(unavailable_items))
    ]
    if not unavail_samples:
        unavail_samples = [
            MetricSample(
                "meterproof_source_unavailable", {"component": "none", "target": "none"}, 0
            )
        ]
    families.append(
        PrometheusMetricFamily(
            "meterproof_source_unavailable",
            "gauge",
            "1 for components/targets whose metrics were unavailable at scrape time.",
            unavail_samples,
        )
    )
    families.append(
        PrometheusMetricFamily(
            "meterproof_exporter_scrape_duration_seconds",
            "gauge",
            "Wall-clock duration of operator metrics polling.",
            [
                MetricSample(
                    "meterproof_exporter_scrape_duration_seconds", {}, time.monotonic() - start
                )
            ],
        )
    )
    return families, passthrough_blocks


def render_exporter_text(**kwargs: Any) -> str:
    """Collect and render combined Prometheus exposition text."""
    families, passthrough = collect_metrics_families(**kwargs)
    out = render_prometheus_text(families)
    for block in passthrough:
        out += block
    return out


def serve_exporter(
    *,
    host: str,
    port: int,
    collector_kwargs: Mapping[str, Any],
) -> ThreadingHTTPServer:
    """Run the operator-only Prometheus text exporter HTTP server with non-blocking cache."""
    import threading

    cached_body = render_exporter_text(**collector_kwargs).encode("utf-8")
    cache_lock = threading.Lock()
    stop_event = threading.Event()

    def _refresher() -> None:
        nonlocal cached_body
        while not stop_event.wait(1.5):
            try:
                fresh = render_exporter_text(**collector_kwargs).encode("utf-8")
                with cache_lock:
                    cached_body = fresh
            except Exception as exc:  # noqa: BLE001
                logging.getLogger(__name__).warning(
                    "exporter_refresh_failed: %s", type(exc).__name__
                )

    refresh_thread = threading.Thread(target=_refresher, daemon=True)
    refresh_thread.start()

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/healthz":
                body = b'{"status":"ok","service":"p6_exporter"}\n'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path != "/metrics":
                self.send_response(404)
                self.end_headers()
                return
            with cache_lock:
                body = cached_body
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer((host, port), _Handler)
    orig_close = server.server_close

    def _close_with_stop() -> None:
        stop_event.set()
        orig_close()

    server.server_close = _close_with_stop  # type: ignore[method-assign]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="METERPROOF P6.2 operator Prometheus exporter.")
    parser.add_argument("--host", default=os.getenv("METERPROOF_EXPORTER_HOST", "127.0.0.1"))
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("METERPROOF_EXPORTER_PORT", "9100"))
    )
    parser.add_argument("--pg-dsn", default=os.getenv("METERPROOF_METRICS_DATABASE_URL"))
    parser.add_argument("--connect-url", default=os.getenv("METERPROOF_CONNECT_URL"))
    parser.add_argument(
        "--connector-name",
        default=os.getenv("METERPROOF_CONNECTOR_NAME", "meterproof-outbox-connector"),
    )
    parser.add_argument("--slot-name", action="append", default=[])
    parser.add_argument("--flink-url", default=os.getenv("METERPROOF_FLINK_URL"))
    parser.add_argument("--kafka-container", default=os.getenv("METERPROOF_KAFKA_CONTAINER"))
    parser.add_argument("--kafka-group", action="append", default=[])
    parser.add_argument("--api-state-file", action="append", default=[], help="name=path")
    parser.add_argument("--api-metrics-url", action="append", default=[], help="name=url")
    parser.add_argument("--conflict-state-file", type=Path, default=None)
    parser.add_argument("--once", action="store_true", help="Print /metrics once and exit 0.")
    args = parser.parse_args(argv)

    api_state_files: dict[str, Path] = {}
    for item in args.api_state_file:
        name, raw_path = item.split("=", 1)
        api_state_files[name] = Path(raw_path)

    api_metrics_urls: dict[str, str] = {}
    for item in args.api_metrics_url:
        name, raw_url = item.split("=", 1)
        api_metrics_urls[name] = raw_url

    collector_kwargs: dict[str, Any] = {
        "pg_dsn": args.pg_dsn,
        "connect_url": args.connect_url,
        "connector_name": args.connector_name,
        "slot_names": tuple(args.slot_name) if args.slot_name else ("meterproof_outbox_slot",),
        "flink_url": args.flink_url,
        "kafka_container": args.kafka_container,
        "kafka_groups": tuple(args.kafka_group),
        "api_state_files": api_state_files,
        "api_metrics_urls": api_metrics_urls,
        "conflict_state_file": args.conflict_state_file,
    }
    if args.once:
        sys.stdout.write(render_exporter_text(**collector_kwargs))
        return 0

    server = serve_exporter(host=args.host, port=args.port, collector_kwargs=collector_kwargs)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
