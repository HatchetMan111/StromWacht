import { StromWachtCard } from "./element.jsx";

const CARD_TYPE = "stromwacht-card";

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, StromWachtCard);
}

// Lovelace-Karten-Registrierung (damit die Karte im Karten-Picker auftaucht)
window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: "StromWacht Card",
    description: "Frühwarnung für Stromkreise – Übersicht der StromWacht-Integration",
    preview: true,
  });
}
