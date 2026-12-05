/* Demo: StromWacht-Card mit Mock-Daten außerhalb von Home Assistant testen. */
import "../main.js";

/* Fallback für <ha-icon>, falls HA nicht geladen ist (nur Demo!). */
if (!customElements.get("ha-icon")) {
  const EMOJI = {
    "mdi:home-lightning-bolt-outline": "⚡",
    "mdi:home-lightning-bolt": "🏠",
    "mdi:power-socket-de": "🔌",
    "mdi:shield-alert-outline": "🛡️",
  };
  class HaIconFallback extends HTMLElement {
    static get observedAttributes() {
      return ["icon"];
    }
    connectedCallback() {
      this._update();
    }
    attributeChangedCallback() {
      this._update();
    }
    set icon(value) {
      this.setAttribute("icon", value);
    }
    get icon() {
      return this.getAttribute("icon");
    }
    _update() {
      this.textContent = EMOJI[this.getAttribute("icon")] ?? "•";
    }
  }
  customElements.define("ha-icon", HaIconFallback);
}

const vor = (minuten) => new Date(Date.now() - minuten * 60000).toISOString();

const status = (name, state, nachricht, extra = {}) => ({
  state,
  attributes: { friendly_name: name, nachricht, aktive_regeln: [], sammelt: false, ...extra },
});

const MOCK_STATES = {
  "sensor.stromwacht_kuche_status": status(
    "StromWacht Küche Status",
    "kritisch",
    "Strom 12.0 A über dem Grenzwert 10 A.",
    {
      aktive_regeln: ["ueberstrom"],
      seit: vor(4),
      leistung_w: 2748.0,
      strom_a: 12.0,
      spannung_v: 229.0,
      zuleitung_ohm: 0.41,
    }
  ),
  "sensor.stromwacht_gefrierschrank_status": status(
    "StromWacht Gefrierschrank Status",
    "warnung",
    "142 Wh in der Stunde 03–04 Uhr, üblich 96 Wh (± 4).\n6 Schaltzyklen in der Stunde 03–04 Uhr, üblich 2 (± 0).",
    {
      aktive_regeln: ["stundenenergie", "zyklen"],
      seit: vor(12),
      leistung_w: 118.0,
      strom_a: 0.52,
      spannung_v: 231.4,
    }
  ),
  "sensor.stromwacht_werkstatt_status": status(
    "StromWacht Werkstatt Status",
    "normal",
    "Alles im grünen Bereich.",
    { leistung_w: 12.0, strom_a: 0.05, spannung_v: 230.2, zuleitung_ohm: 0.28 }
  ),
  "sensor.stromwacht_wohnzimmer_status": status(
    "StromWacht Wohnzimmer Status",
    "normal",
    "StromWacht sammelt noch Basisdaten …",
    { sammelt: true, leistung_w: 46.5, spannung_v: 230.0 }
  ),
  "sensor.stromwacht_haus_status": status(
    "StromWacht Haus Status",
    "normal",
    "Alles im grünen Bereich.",
    { leistung_w: 1420.0, rest_w: 545.0, zu_traege: false }
  ),
};

const mockHass = { states: MOCK_STATES };

/* hass.states-Werte tragen immer ihre entity_id — im Mock nachträglich gesetzt. */
for (const [entity_id, stateObj] of Object.entries(MOCK_STATES)) {
  stateObj.entity_id = entity_id;
}

customElements.whenDefined("stromwacht-card").then(() => {
  const card = document.getElementById("card");
  card.setConfig({ title: "StromWacht" });
  card.hass = mockHass;

  const card2 = document.getElementById("card-config");
  card2.setConfig({
    title: "Nur Küche & Haus",
    entities: ["sensor.stromwacht_kuche_status", "sensor.stromwacht_haus_status"],
  });
  card2.hass = mockHass;
});
