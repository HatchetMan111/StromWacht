import { StromWachtCard } from "./element.jsx";

customElements.define("stromwacht-card", StromWachtCard);

// Lovelace-Karten-Registrierung (damit die Karte im Karten-Picker auftaucht)
window.customCards = window.customCards || [];
window.customCards.push({
  type: "stromwacht-card",
  name: "StromWacht Card",
  description: "Frühwarnung für Stromkreise – Übersicht der StromWacht-Integration",
});
