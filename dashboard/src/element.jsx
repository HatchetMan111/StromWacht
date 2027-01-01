import { createElement } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";

/** Custom-Element-Wrapper: verbindet Home Assistant (hass) mit React. */
export class StromWachtCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._config = { title: "StromWacht" };
    this._root = null;
    this._frame = null;
    this._sig = "";
    this._lastConnected = undefined;
  }

  set hass(hass) {
    this._hass = hass;
    const connected = hass ? hass.connected : undefined;
    const sig = this._stateSig(hass);
    if (sig === this._sig && connected === this._lastConnected) return;
    this._sig = sig;
    this._lastConnected = connected;
    this._scheduleRender();
  }

  get hass() {
    return this._hass;
  }

  setConfig(config) {
    if (!config || typeof config !== "object" || Array.isArray(config)) {
      throw new Error("Ungültige Konfiguration für die StromWacht-Card");
    }
    this._config = { title: "StromWacht", ...config };
    this._sig = "";
    this._scheduleRender();
  }

  connectedCallback() {
    this._scheduleRender();
  }

  disconnectedCallback() {
    if (this._frame !== null) {
      cancelAnimationFrame(this._frame);
      this._frame = null;
    }
  }

  static getStubConfig() {
    return {};
  }

  getCardSize() {
    return 4;
  }

  static getGridOptions() {
    return { min_rows: 2 };
  }

  getGridOptions() {
    return StromWachtCard.getGridOptions();
  }

  _stateSig(hass) {
    if (!hass || !hass.states) return "";
    let ids;
    if (Array.isArray(this._config.entities) && this._config.entities.length) {
      ids = [...this._config.entities];
    } else {
      ids = Object.keys(hass.states).filter((id) =>
        id.startsWith("sensor.stromwacht_")
      );
    }
    ids.sort();
    return ids
      .map((id) => {
        const state = hass.states[id];
        return `${id}:${state ? state.state : ""}:${state ? state.last_updated : ""}`;
      })
      .join("|");
  }

  _scheduleRender() {
    if (this._frame !== null) return;
    this._frame = requestAnimationFrame(() => {
      this._frame = null;
      this._render();
    });
  }

  _render() {
    if (!this._hass) return;
    if (!this._root) {
      this._root = createRoot(this.shadowRoot);
    }
    this._root.render(
      createElement(App, {
        hass: this._hass,
        config: this._config,
        onMoreInfo: (entityId) => {
          this.dispatchEvent(
            new CustomEvent("hass-more-info", {
              bubbles: true,
              composed: true,
              detail: { entityId },
            })
          );
        },
      })
    );
  }
}
