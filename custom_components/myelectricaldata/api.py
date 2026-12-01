"""Client de la passerelle MyElectricalData V2 (format de réponse Data Connect 2026)."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import aiohttp

from .const import API_BASE, API_FORMAT, API_FORMAT_HEADER

_LOGGER = logging.getLogger(__name__)


class MyElectricalDataError(Exception):
    """Erreur générique de l'API."""


class AuthError(MyElectricalDataError):
    """client_secret refusé (401/403)."""


class QuotaExceededError(MyElectricalDataError):
    """Quota journalier de la passerelle atteint."""


class MyElectricalDataApi:
    """Appels authentifiés vers /api de la passerelle V2.

    La passerelle accepte directement le client_secret comme jeton Bearer.
    Toutes les réponses sont enveloppées dans {"success", "data", "error"}.
    """

    def __init__(self, session: aiohttp.ClientSession, client_secret: str) -> None:
        self._session = session
        self._client_secret = client_secret

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = f"{API_BASE}{path}"
        headers = {
            "Authorization": f"Bearer {self._client_secret}",
            "Accept": "application/json",
            API_FORMAT_HEADER: API_FORMAT,
        }
        async with self._session.get(
            url, headers=headers, params=params, timeout=aiohttp.ClientTimeout(total=60)
        ) as resp:
            if resp.status in (401, 403):
                raise AuthError(f"Accès refusé ({resp.status})")
            if resp.status == 429:
                raise QuotaExceededError("Quota journalier dépassé (HTTP 429)")
            if resp.status != 200:
                raise MyElectricalDataError(f"Erreur API {resp.status} — {path}")
            body = await resp.json(content_type=None)

        if not isinstance(body, dict):
            raise MyElectricalDataError(f"Réponse inattendue — {path}")
        if body.get("success") is False:
            error = body.get("error") or {}
            code = error.get("code", "UNKNOWN")
            message = error.get("message", "")
            if code in ("RATE_LIMIT_EXCEEDED", "ENEDIS_RATE_LIMITED"):
                raise QuotaExceededError(f"{code}: {message}")
            if code == "ENEDIS_ACCESS_DENIED":
                raise AuthError(f"{code}: {message}")
            if code == "NO_DATA":
                return None
            raise MyElectricalDataError(f"{code}: {message}")
        return body.get("data")

    async def list_pdls(self) -> list[str]:
        """usage_point_id des PDL rattachés au compte."""
        data = await self._get("/pdl") or []
        return [p["usage_point_id"] for p in data if p.get("usage_point_id")]

    async def consumption_daily(self, pdl: str, start: date, end: date) -> list[dict]:
        """Consommation journalière (Wh). `end` est exclu (données jusqu'à J-1)."""
        data = await self._get(
            f"/enedis/consumption/daily/{pdl}", {"start": str(start), "end": str(end)}
        )
        return measure_points(data)

    async def consumption_detail(self, pdl: str, start: date, end: date) -> list[dict]:
        """Courbe de charge 30 min (W), 7 jours max. `end` est exclu."""
        data = await self._get(
            f"/enedis/consumption/detail/{pdl}", {"start": str(start), "end": str(end)}
        )
        return measure_points(data)


def measure_points(data: Any) -> list[dict]:
    """Points d'une mesure 2026 : grandeur[0].points[] = {v: "valeur", d: "date", p?, n?}."""
    if not isinstance(data, dict):
        return []
    grandeurs = data.get("grandeur") or []
    if not grandeurs:
        return []
    points = []
    for point in grandeurs[0].get("points") or []:
        value, stamp = point.get("v"), point.get("d")
        if value is None or not stamp:
            continue
        try:
            points.append({"d": str(stamp), "v": float(value)})
        except (TypeError, ValueError):
            continue
    points.sort(key=lambda p: p["d"])
    return points
