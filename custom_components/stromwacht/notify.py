"""Meldewege: dauerhafte HA-Meldung immer sofort, Push optional und ruhigezeitfähig."""
from __future__ import annotations

import hashlib
import logging
import re
import unicodedata

from homeassistant.core import HomeAssistant

from .const import DOMAIN, REGEL_TEXT
from .core.model import DISCLAIMER, KRITISCH, WARNUNG, Finding
from .core.tracker import ALARM, ENTWARNUNG

_LOGGER = logging.getLogger(__name__)

STUFE = {KRITISCH: "🔴 Kritisch", WARNUNG: "🟠 Warnung"}
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _slug(text: str) -> str:
    """Stabile ID für die dauerhafte Meldung: „Küche:ueberstrom“ → „kueche_ueberstrom…“.

    Der Endung anhängende Kurz-Hash verhindert Kollisionen, wenn zwei
    Kreise nach dem Slug gleich hießen (z. B. „Küche“ und „Kueche“).
    """
    text = text.lower().translate(_UMLAUTE)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:60]
    hash_ = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
    return f"{slug}_{hash_}"


def _titel(finding: Finding) -> str:
    return f"StromWacht – {STUFE.get(finding.state, '')}: {finding.kreis}".replace("  ", " ")


def _text(finding: Finding) -> str:
    return f"{finding.message}\n\n→ {finding.tipp}\n\n⚠️ {DISCLAIMER}"


async def async_ha_meldung(hass: HomeAssistant, finding: Finding, art: str) -> None:
    """Dauerhafte Meldung in HA schreiben (Alarm) oder löschen (Entwarnung). Immer sofort."""
    notification_id = f"{DOMAIN}_{_slug(finding.key)}"
    if art == ENTWARNUNG:
        if hass.services.has_service("persistent_notification", "dismiss"):
            await hass.services.async_call(
                "persistent_notification",
                "dismiss",
                {"notification_id": notification_id},
                blocking=False,
            )
        return
    if hass.services.has_service("persistent_notification", "create"):
        await hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": _titel(finding),
                "message": _text(finding),
                "notification_id": notification_id,
            },
            blocking=False,
        )


async def async_push(
    hass: HomeAssistant,
    finding: Finding,
    art: str,
    notify_service: str | None = None,
) -> None:
    """Push über einen Notify-Dienst, sofern einer gewählt wurde."""
    if not notify_service:
        return
    domain, _, service = notify_service.strip().partition(".")
    if not service or not hass.services.has_service(domain, service):
        _LOGGER.warning("StromWacht: Push-Dienst %s existiert nicht", notify_service)
        return
    if art == ENTWARNUNG:
        titel = f"StromWacht – Entwarnung: {finding.kreis}"
        regel = REGEL_TEXT.get(finding.regel, finding.regel)
        text = f"{regel} in „{finding.kreis}“ ist wieder weg."
    else:
        titel = _titel(finding)
        text = _text(finding)
    await hass.services.async_call(
        domain, service, {"title": titel, "message": text}, blocking=False
    )
