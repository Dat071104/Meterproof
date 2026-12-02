"""F7 policy mutation controls, run before installing revision 0004."""

import os

import psycopg
import pytest
from conftest import DATABASE_URL

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in required"),
]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE meterproof.price_policies SET unit_price_usd=0.07",
        "DELETE FROM meterproof.price_policies",
    ],
)
def test_f7_price_policy_is_append_only(statement: str) -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        try:
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match="append-only"):
                connection.execute(statement)
        finally:
            connection.rollback()
