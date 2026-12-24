"""Conservative disk headroom between fresh WAL drill samples."""

from dataclasses import dataclass


@dataclass
class DiskReservation:
    """Charge every admitted cost until the next fresh disk observation.

    The drill samples after EVERY paused/invalidation batch (k=1). Reusing that
    observation at the following admission removes duplicate disk/container
    probes, without spending the same margin twice. This bounds this fixture's
    reserved allocations only; unrelated writers and empirical query/checkpoint
    costs are not a universal disk-consumption bound.
    """

    docker_free: int
    host_free: int
    reserved: int = 0

    def available(self) -> tuple[int, int]:
        return self.docker_free - self.reserved, self.host_free - self.reserved

    def charge(self, cost: int) -> None:
        if cost < 0:
            raise ValueError("negative disk reservation")
        self.reserved += cost

    def refresh(self, *, docker_free: int, host_free: int) -> None:
        self.docker_free, self.host_free = docker_free, host_free
        self.reserved = 0
