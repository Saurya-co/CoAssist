"""M0 scheduler stub.

Picks the first *configured* provider in config order; exposes all configured
providers so the CLI can do one-shot failover on errors.

M2 replaces this with the real quota-aware scheduler: capability match, SQLite
quota ledger, cooldowns, latency-history ranking, and single-shot escalation.
The interface (pick / candidates) is designed to survive that upgrade.
"""

from __future__ import annotations

from .providers import Provider


class Scheduler:
    def __init__(self, providers: dict[str, Provider], order: list[str]):
        self.providers = providers
        self.order = [n for n in order if n in providers] + [
            n for n in providers if n not in order
        ]

    def configured(self) -> list[Provider]:
        return [self.providers[n] for n in self.order if self.providers[n].configured()]

    def pick(self) -> Provider | None:
        ready = self.configured()
        return ready[0] if ready else None

    def candidates(self) -> list[Provider]:
        """All configured providers, best first — for one-shot failover."""
        return self.configured()
