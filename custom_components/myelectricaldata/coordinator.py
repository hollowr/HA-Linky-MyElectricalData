import logging
import json
import os
from datetime import date, timedelta, datetime, timezone

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import UnitOfEnergy

from .api import AuthError, MyElectricalDataApi, MyElectricalDataError, QuotaExceededError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STATS_STATISTIC_ID = f"{DOMAIN}:linky_energy_total"
# Début de l'historique rapatrié au premier démarrage (cache local vide)
HISTORY_START = date(2025, 1, 1)
# Enedis limite le journalier à 365 jours par appel
HISTORY_CHUNK_DAYS = 365


class MyElectricalDataCoordinator(DataUpdateCoordinator):

    def __init__(self, hass: HomeAssistant, pdl: str, token: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(hours=6),
        )
        self.pdl = pdl
        self.api = MyElectricalDataApi(async_get_clientsession(hass), token)
        self._history_injected = False
        self._daily_cache = {}
        self._daily_cache_date = None
        self._last_data = None
        self._history_cache_file = os.path.join(
            hass.config.path(".storage"), f"myelectricaldata_history_{pdl}.json"
        )
        self._cache_loaded = False

    def _load_local_history_cache(self) -> None:
        """Load historical data from local cache file."""
        if os.path.exists(self._history_cache_file):
            try:
                with open(self._history_cache_file, "r") as f:
                    data = json.load(f)
                    self._daily_cache = data.get("daily", {})
                    self._history_injected = data.get("injected", False)
                    _LOGGER.debug(f"Loaded {len(self._daily_cache)} days from local cache")
            except Exception as err:
                _LOGGER.warning(f"Failed to load history cache: {err}")

    def _save_local_history_cache(self) -> None:
        """Save historical data to local cache file."""
        try:
            with open(self._history_cache_file, "w") as f:
                json.dump(
                    {"daily": self._daily_cache, "injected": self._history_injected},
                    f,
                )
        except Exception as err:
            _LOGGER.warning(f"Failed to save history cache: {err}")

    async def _async_update_data(self) -> dict:
        today = date.today()
        yesterday = today - timedelta(days=1)
        week_ago = today - timedelta(days=7)

        if not self._cache_loaded:
            await self.hass.async_add_executor_job(self._load_local_history_cache)
            self._cache_loaded = True

        try:
            # Premier démarrage sans cache : rapatrier l'historique par tranches de 365 jours
            if not self._daily_cache:
                await self._backfill_history(today)

            # Journalier récent uniquement (8 jours) pour économiser le quota ; `end` exclu → J-1
            if self._daily_cache_date != today:
                daily_points = await self.api.consumption_daily(
                    self.pdl, today - timedelta(days=8), today
                )
                self._daily_cache.update(
                    {p["d"][:10]: round(p["v"] / 1000, 2) for p in daily_points}
                )
                self._daily_cache_date = today
                await self.hass.async_add_executor_job(self._save_local_history_cache)

            # Courbe de charge de la veille (W) pour la puissance actuelle / max
            lc_points = await self.api.consumption_detail(self.pdl, yesterday, today)

        except AuthError as err:
            raise ConfigEntryAuthFailed(
                "client_secret MyElectricalData V2 refusé — reconfigurer l'intégration"
            ) from err
        except QuotaExceededError as err:
            _LOGGER.warning("MyElectricalData: %s", err)
            if self._last_data:
                return self._last_data
            raise UpdateFailed(str(err)) from err
        except MyElectricalDataError as err:
            raise UpdateFailed(str(err)) from err
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Erreur connexion: {err}") from err

        # Use cached daily data
        daily_by_date = self._daily_cache

        # Calculate cumulative total from all cached data
        cumulative = 0.0
        cumulative_by_date = {}
        for d in sorted(daily_by_date):
            cumulative = round(cumulative + daily_by_date[d], 2)
            cumulative_by_date[d] = cumulative

        # Puissance actuelle = dernier point de la courbe de charge
        current_power = int(lc_points[-1]["v"]) if lc_points else 0

        # Inject historical statistics once (persisted to file)
        if not self._history_injected:
            await self._inject_statistics(cumulative_by_date)
            self._history_injected = True
            await self.hass.async_add_executor_job(self._save_local_history_cache)

        data = {
            "today_kwh":       daily_by_date.get(str(today), daily_by_date.get(str(yesterday), 0.0)),
            "yesterday_kwh":   daily_by_date.get(str(yesterday), 0.0),
            "week_kwh":        round(sum(v for k, v in daily_by_date.items() if k >= str(week_ago)), 2),
            "current_power":   current_power,
            "max_power_today": max((int(p["v"]) for p in lc_points), default=0),
            "total_kwh":       cumulative_by_date.get(str(yesterday), 0.0),
            "daily_history":   daily_by_date,
        }
        self._last_data = data
        return data

    async def _backfill_history(self, today: date) -> None:
        chunk_start = HISTORY_START
        while chunk_start < today:
            chunk_end = min(chunk_start + timedelta(days=HISTORY_CHUNK_DAYS), today)
            points = await self.api.consumption_daily(self.pdl, chunk_start, chunk_end)
            self._daily_cache.update({p["d"][:10]: round(p["v"] / 1000, 2) for p in points})
            chunk_start = chunk_end
        _LOGGER.info("Linky: %d jours d'historique récupérés", len(self._daily_cache))

    async def _inject_statistics(self, cumulative_by_date: dict) -> None:
        metadata = StatisticMetaData(
            has_mean=False,
            has_sum=True,
            name="Linky — Énergie totale",
            source=DOMAIN,
            statistic_id=STATS_STATISTIC_ID,
            unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        )

        statistics = [
            StatisticData(
                start=datetime.fromisoformat(day_str).replace(
                    hour=23, minute=0, second=0, tzinfo=timezone.utc
                ),
                sum=kwh,
            )
            for day_str, kwh in sorted(cumulative_by_date.items())
        ]

        async_add_external_statistics(self.hass, metadata, statistics)
        _LOGGER.info("Linky: %d jours injectés dans les statistiques HA", len(statistics))
