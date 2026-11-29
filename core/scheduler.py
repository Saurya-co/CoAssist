"""Quota-aware scheduler (M2).

Selection:
    candidates(required_caps) =
        configured ∧ has all capabilities ∧ not cooling down ∧ quota left
        ranked by: latency history (TTFT) → quota health → tier → config order

Outcomes are reported back (report_success / report_failure) so the ledger
learns: cooldowns from real 429s/5xx, latency from real streams, remaining
quota from real rate-limit headers (self-correction, VISION §4).

Escalation (once, never in loops): escalation_target() prefers the current
provider's configured escalation_model, else the highest-tier other provider.
"""

from __future__ import annotations

import time

from .config import ProviderConfig, SchedulerCfg
from .providers import Provider, RateInfo
from .quota import QuotaLedger


class Scheduler:
    def __init__(
        self,
        providers: dict[str, Provider],
        order: list[str],
        ledger: QuotaLedger,
        cfg: SchedulerCfg,
        provider_cfgs: dict[str, ProviderConfig] | None = None,
    ):
        self.providers = providers
        self.order = [n for n in order if n in providers] + [
            n for n in providers if n not in order
        ]
        self.ledger = ledger
        self.cfg = cfg
        self.provider_cfgs = provider_cfgs or {}

    def _pcfg(self, name: str) -> ProviderConfig | None:
        return self.provider_cfgs.get(name)

    # ----------------------------------------------------------- selection

    def candidates(self, required_caps: set[str] | None = None) -> list[Provider]:
        now = time.time()
        ready: list[tuple[float, float, int, int, Provider]] = []
        for index, name in enumerate(self.order):
            provider = self.providers.get(name)
            if provider is None or not provider.configured():
                continue
            pcfg = self._pcfg(name)
            if pcfg is not None and not pcfg.enabled:
                continue
            caps = set(pcfg.capabilities) if pcfg else {"tools"}
            if required_caps and not required_caps.issubset(caps):
                continue
            if self.ledger.is_cooling(name, now):
                continue
            quota = pcfg.quota if pcfg else {}
            if not self.ledger.has_quota(
                name,
                quota.get("requests_per_minute"),
                quota.get("requests_per_day"),
                now,
                self.cfg.rpm_safety_margin,
            ):
                continue
            latency = self.ledger.avg_ttft(
                name, self.cfg.latency_window, now
            )
            score_latency = (
                latency if latency is not None else self.cfg.unknown_latency_ms
            )
            health = self.ledger.quota_health(
                name,
                quota.get("requests_per_minute"),
                quota.get("requests_per_day"),
                now,
                self.cfg.rpm_safety_margin,
                tokens_per_minute=quota.get("tokens_per_minute"),
            )
            tier = pcfg.tier if pcfg else 2
            ready.append((score_latency, -health, tier, index, provider))
        ready.sort(key=lambda item: item[:4])
        return [item[4] for item in ready]

    def can_dispatch(
        self, provider: Provider, estimated_tokens: int = 0, now: float | None = None
    ) -> bool:
        """Would ONE request of `estimated_tokens` input tokens be allowed?

        Called after the agent has trimmed the request for this specific
        provider, so the input-token window is judged against what we will
        actually send rather than the untrimmed history. Providers that would
        return 429 on input throughput are skipped instead of burned.
        """
        pcfg = self._pcfg(provider.name)
        quota = pcfg.quota if pcfg else {}
        return self.ledger.has_quota(
            provider.name,
            quota.get("requests_per_minute"),
            quota.get("requests_per_day"),
            now if now is not None else time.time(),
            self.cfg.rpm_safety_margin,
            tokens_per_minute=quota.get("tokens_per_minute"),
            estimated_tokens=estimated_tokens,
        )

    def pick(self, required_caps: set[str] | None = None) -> Provider | None:
        candidates = self.candidates(required_caps)
        return candidates[0] if candidates else None

    # ------------------------------------------------------------- reports

    def report_success(
        self,
        provider: Provider,
        model: str | None,
        latency_ms: float | None,
        ttft_ms: float | None,
        rate_info: RateInfo | None,
        usage: dict | None = None,
        now: float | None = None,
    ) -> None:
        usage = usage or {}
        self.ledger.record(
            provider.name,
            model,
            "ok",
            latency_ms=latency_ms,
            ttft_ms=ttft_ms,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            now=now,
        )
        self.ledger.update_rate_state(provider.name, rate_info, now)

    def report_failure(
        self, provider: Provider, model: str | None, exc: Exception, now: float | None = None
    ) -> None:
        self.ledger.record_outcome(provider.name, model, exc, now)
        self.ledger.report_failure(provider.name, exc, self.cfg, now)

    # ----------------------------------------------------------- escalation

    def escalation_target(
        self,
        current_name: str,
        current_model: str | None,
        required_caps: set[str] | None = None,
    ) -> tuple[Provider, str] | None:
        """Stronger/different free model for ONE verification-failure retry."""
        current = self.providers.get(current_name)
        if current is None:
            return None
        pcfg = self._pcfg(current_name)
        if (
            pcfg
            and pcfg.escalation_model
            and pcfg.escalation_model != current_model
        ):
            return current, pcfg.escalation_model
        # Otherwise: highest-tier other provider that is currently usable.
        current_tier = pcfg.tier if pcfg else 0
        for other in self.candidates(required_caps):
            if other.name == current_name:
                continue
            other_cfg = self._pcfg(other.name)
            other_tier = other_cfg.tier if other_cfg else 0
            if other_tier > current_tier:
                return other, None  # None = provider's default model
        return None

    # ---------------------------------------------------------------- stats

    def status_rows(self, now: float | None = None) -> list[dict]:
        now = now if now is not None else time.time()
        rows = []
        for name in self.order:
            provider = self.providers.get(name)
            if provider is None:
                continue
            pcfg = self._pcfg(name)
            quota = pcfg.quota if pcfg else {}
            rows.append(
                {
                    "provider": name,
                    "configured": provider.configured(),
                    "rpm_limit": quota.get("requests_per_minute"),
                    "rpm_now": self.ledger.rpm(name, now),
                    "daily_limit": quota.get("requests_per_day"),
                    "daily_now": self.ledger.daily(name, now),
                    "remaining_hdr": self.ledger.rate_remaining(name, now),
                    "cooldown": self.ledger.cooldown_remaining(name, now),
                    "avg_ttft": self.ledger.avg_ttft(
                        name, self.cfg.latency_window, now
                    ),
                    "health": self.ledger.quota_health(
                        name,
                        quota.get("requests_per_minute"),
                        quota.get("requests_per_day"),
                        now,
                        self.cfg.rpm_safety_margin,
                    ),
                }
            )
        return rows
