import os
from pathlib import Path

import pytest

SQL_PATH = Path(__file__).resolve().parents[2] / "pipelines" / "sql_spike" / "reducer.sql"


def test_postgres_round_half_even_xx5_values() -> None:
    dsn = os.environ.get("METERPROOF_SQL_DSN")
    if not dsn:
        pytest.skip("set METERPROOF_SQL_DSN to run the SQL integration check")

    import psycopg

    assertion = """
SELECT CASE
    WHEN meterproof_round_half_even('1.005'::numeric, 2) = '1.00'::numeric
     AND meterproof_round_half_even('1.015'::numeric, 2) = '1.02'::numeric
     AND meterproof_round_half_even('-1.005'::numeric, 2) = '-1.00'::numeric
    THEN 'PASS'
    ELSE 'FAIL'
END;
"""

    connection = psycopg.connect(dsn, autocommit=True)
    try:
        connection.execute("BEGIN")
        # No parameters plus prepare=False uses simple-query mode for the multi-statement DDL.
        connection.execute(SQL_PATH.read_text(encoding="utf-8"), prepare=False)
        result = connection.execute(assertion).fetchone()
        assert result == ("PASS",)
    finally:
        try:
            connection.execute("ROLLBACK")
        finally:
            connection.close()
