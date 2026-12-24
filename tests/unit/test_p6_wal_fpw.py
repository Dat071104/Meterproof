"""One-authorized-attempt controls for the observed FPW admission breach."""

import pytest

from tools.meterproof import p6_wal_drill as drill


def test_observed_fpw_batch_cannot_be_admitted_as_one_mib() -> None:
    # Real failed sample at ddad814: paused_batch_35, 450 rows x 650 bytes.
    observed_fpw_wal = 1_910_352
    assert observed_fpw_wal > drill.MAX_BATCH_WAL_BYTES
    bound = drill.fpw_insert_wal_bound(rows=450, payload_bytes=650, block_size=8192)
    assert bound >= observed_fpw_wal
    executed = False
    with pytest.raises(drill.WalBudgetRefusalError, match="FPW"):
        drill.reserve_insert_batch(
            rows=450,
            payload_bytes=650,
            block_size=8192,
            max_batch_wal_bytes=drill.MAX_BATCH_WAL_BYTES,
        )
        executed = True
    assert not executed


@pytest.mark.parametrize("payload", [500, 650])
def test_selected_batch_reserves_record_and_full_page_images(payload: int) -> None:
    reservation = drill.reserve_insert_batch(
        rows=drill.DRILL_BATCH_ROWS,
        payload_bytes=payload,
        block_size=8192,
        max_batch_wal_bytes=drill.MAX_BATCH_WAL_BYTES,
        isolated_checkpoint_schedule=True,
    )
    assert reservation <= drill.MAX_BATCH_WAL_BYTES
    # Full-page images, not just uncompressed row payload, dominate the reservation.
    assert reservation > drill.DRILL_BATCH_ROWS * payload * 2


def test_larger_database_pages_refuse_before_insert() -> None:
    with pytest.raises(drill.WalBudgetRefusalError, match="FPW"):
        drill.reserve_insert_batch(
            rows=drill.DRILL_BATCH_ROWS,
            payload_bytes=650,
            block_size=32768,
            max_batch_wal_bytes=drill.MAX_BATCH_WAL_BYTES,
        )


def test_selected_batch_refuses_without_verified_isolation() -> None:
    with pytest.raises(drill.WalBudgetRefusalError, match="FPW"):
        drill.reserve_insert_batch(
            rows=drill.DRILL_BATCH_ROWS,
            payload_bytes=650,
            block_size=8192,
            max_batch_wal_bytes=drill.MAX_BATCH_WAL_BYTES,
        )


def test_fix4_selected_225_rows_fit_unchanged_cap() -> None:
    assert drill.DRILL_BATCH_ROWS == 225
    assert (
        drill.reserve_insert_batch(
            rows=drill.DRILL_BATCH_ROWS,
            payload_bytes=650,
            block_size=8192,
            max_batch_wal_bytes=1024 * 1024,
            isolated_checkpoint_schedule=True,
        )
        == 973_898
    )


def test_cached_disk_headroom_charges_every_intervening_operation() -> None:
    from tools.meterproof.p6_wal_budget import DiskReservation

    reserve = drill.MIN_FREE_DISK_BYTES
    disk = DiskReservation(docker_free=reserve + 900_000, host_free=reserve + 800_000)
    disk.charge(600_000)
    assert disk.available() == (reserve + 300_000, reserve + 200_000)
    docker, host = disk.available()
    with pytest.raises(drill.WalBudgetRefusalError, match="reserve"):
        drill.check_operation_admission(
            operation="next_insert",
            worst_case_wal_bytes=250_000,
            current_wal_bytes=0,
            max_wal_gen_bytes=drill.MAX_WAL_GEN_BYTES,
            elapsed_seconds=1,
            max_elapsed_seconds=120,
            docker_free_bytes=docker,
            host_free_bytes=host,
            min_free_disk_bytes=reserve,
        )
    disk.refresh(docker_free=reserve + 1_000_000, host_free=reserve + 1_000_000)
    assert disk.available() == (reserve + 1_000_000, reserve + 1_000_000)
