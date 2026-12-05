import { useMemo } from "react";

/* ------------------------------------------------------------------ */
/* Status-Farben (orientiert an Home-Assistant-Alarmfarben)            */
/* ------------------------------------------------------------------ */
const STATUS = {
  kritisch: { color: "#f44336", label: "Kritisch" },
  warnung: { color: "#ff9800", label: "Warnung" },
  normal: { color: "#4caf50", label: "Normal" },
  sammelt: { color: "#90a4ae", label: "Sammelt" },
};
const RANG = { kritisch: 0, warnung: 1, sammelt: 2, normal: 3 };

/* Die Grenze gehört in jede Ansicht: StromWacht ist keine Schutzeinrichtung. */
const DISCLAIMER = "Frühwarnung, kein Brandschutz – ersetzt weder FI noch Rauchmelder.";

const REGELN = {
  spannung: "Spannung",
  ueberstrom: "Überstrom",
  spruenge: "Stromsprünge",
  zyklen: "Schaltzyklen",
  kurzlauf: "Kurzlauf",
  dauerlauf: "Dauerläufer",
  nachtminimum: "Nachtminimum",
  stundenenergie: "Stundenverbrauch",
  zuleitung: "Zuleitung",
  haus_spitze: "Haus-Spitze",
  haus_nachtminimum: "Nachtminimum Haus",
  rest: "Unvermessener Rest",
  zaehler: "Zähler-Check",
};

const fmt1 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });
const fmt2 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 });

/* ------------------------------------------------------------------ */
/* Daten                                                               */
/* ------------------------------------------------------------------ */

const istStromWacht = (state) =>
  state &&
  state.entity_id?.startsWith("sensor.stromwacht_") &&
  state.attributes &&
  typeof state.attributes.nachricht === "string" &&
  "sammelt" in state.attributes;

function statusOf(state) {
  if (state.state === "kritisch" || state.state === "warnung") return state.state;
  if (state.attributes?.sammelt === true) return "sammelt";
  return "normal";
}

function seitText(iso) {
  if (!iso) return null;
  const ms = Date.now() - new Date(iso).getTime();
  if (!Number.isFinite(ms) || ms < 0) return null;
  const min = Math.floor(ms / 60000);
  if (min < 60) return `seit ${min} min`;
  const h = Math.floor(min / 60);
  if (h < 48) return `seit ${h} h`;
  return `seit ${Math.floor(h / 24)} T.`;
}

function werteVon(attrs) {
  const werte = [];
  const add = (label, wert, einheit, genau, extra = {}) => {
    if (Number.isFinite(wert)) werte.push({ label, text: (genau === 2 ? fmt2 : fmt1).format(wert), einheit, ...extra });
  };
  add("Leistung", attrs.leistung_w, "W", 1);
  add("Strom", attrs.strom_a, "A", 2);
  add("Spannung", attrs.spannung_v, "V", 1);
  add("Zuleitung (experimentell)", attrs.zuleitung_ohm, "Ω", 2);
  add("Unvermessener Rest", attrs.rest_w, "W", 1);
  return werte;
}

function itemVon(state) {
  const attrs = state.attributes ?? {};
  const name = (attrs.friendly_name ?? state.entity_id)
    .replace(/^StromWacht\s+/, "")
    .replace(/\s+Status$/, "");
  return {
    id: state.entity_id,
    name,
    haus: state.entity_id.endsWith("_haus_status"),
    status: statusOf(state),
    nachricht: attrs.nachricht,
    regeln: Array.isArray(attrs.aktive_regeln) ? attrs.aktive_regeln : [],
    seit: seitText(attrs.seit),
    werte: werteVon(attrs),
    traeg: attrs.zu_traege === true,
  };
}

function sammeln(hass, config) {
  if (!hass?.states) return { kreise: [], haus: [] };
  let liste;
  if (Array.isArray(config.entities) && config.entities.length) {
    liste = config.entities.map((id) => hass.states[id]).filter(Boolean);
  } else {
    liste = Object.values(hass.states);
  }
  const items = liste.filter(istStromWacht).map(itemVon);
  const nachRang = (a, b) => RANG[a.status] - RANG[b.status] || a.name.localeCompare(b.name, "de");
  return {
    kreise: items.filter((i) => !i.haus).sort(nachRang),
    haus: items.filter((i) => i.haus).sort(nachRang),
  };
}

/* ------------------------------------------------------------------ */
/* UI                                                                  */
/* ------------------------------------------------------------------ */

function Chip({ children, color, title }) {
  return (
    <span
      className="sw-chip"
      title={title}
      style={color ? { color, borderColor: `${color}66` } : undefined}
    >
      {children}
    </span>
  );
}

function LiveWerte({ werte }) {
  if (!werte.length) return null;
  return (
    <div className="sw-werte">
      {werte.map((w) => (
        <span className="sw-wert" key={w.label} title={w.label}>
          <span className="sw-wert-zahl">{w.text}</span>
          <span className="sw-wert-einheit">{w.einheit}</span>
        </span>
      ))}
    </div>
  );
}

function GruppenKarte({ item, onMoreInfo }) {
  const meta = STATUS[item.status];
  const oeffnen = () => onMoreInfo(item.id);
  return (
    <div
      className="sw-item"
      style={{ borderLeftColor: meta.color }}
      onClick={oeffnen}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          oeffnen();
        }
      }}
      role="button"
      tabIndex={0}
      title="Details anzeigen"
    >
      <div className="sw-item-head">
        <ha-icon
          className="sw-icon"
          icon={item.haus ? "mdi:home-lightning-bolt" : "mdi:power-socket-de"}
          style={{ color: meta.color }}
        />
        <span className="sw-name">{item.name}</span>
        <span className="sw-badge" style={{ background: `${meta.color}22`, color: meta.color }}>
          {meta.label}
        </span>
      </div>
      <LiveWerte werte={item.werte} />
      {item.traeg && (
        <div className="sw-hinweis">Zähler meldet zu träge – die Spitzenregel ist aus</div>
      )}
      <div className="sw-nachricht">{item.nachricht}</div>
      {item.regeln.length > 0 && (
        <div className="sw-chips">
          {item.seit && (
            <Chip color={meta.color} title="Meldung besteht seit">
              {item.seit}
            </Chip>
          )}
          {item.regeln.map((r) => (
            <Chip key={r} title={`Regel: ${r}`}>
              {REGELN[r] ?? r}
            </Chip>
          ))}
        </div>
      )}
    </div>
  );
}

export default function App({ hass, config, onMoreInfo }) {
  const { kreise, haus } = useMemo(() => sammeln(hass, config), [hass, config]);
  const alle = [...kreise, ...haus];
  const anzahl = { kritisch: 0, warnung: 0 };
  for (const item of alle) {
    if (anzahl[item.status] !== undefined) anzahl[item.status]++;
  }

  return (
    <ha-card className="sw-root">
      <style>{STYLES}</style>
      <div className="sw-wrap">
        <div className="sw-header">
          <ha-icon className="sw-title-icon" icon="mdi:home-lightning-bolt-outline" />
          <span className="sw-title">{config.title ?? "StromWacht"}</span>
          <span className="sw-pills">
            {anzahl.kritisch > 0 && (
              <span className="sw-pill" style={{ color: STATUS.kritisch.color }}>
                ● {anzahl.kritisch}
              </span>
            )}
            {anzahl.warnung > 0 && (
              <span className="sw-pill" style={{ color: STATUS.warnung.color }}>
                ● {anzahl.warnung}
              </span>
            )}
          </span>
        </div>

        {alle.length === 0 ? (
          <div className="sw-empty">
            Keine StromWacht-Kreise gefunden. {"\n"}
            Entweder die Integration einrichten oder <code>entities:</code> in der
            Karten-Konfiguration setzen.
          </div>
        ) : (
          <div className="sw-grid">
            {alle.map((item) => (
              <GruppenKarte key={item.id} item={item} onMoreInfo={onMoreInfo} />
            ))}
          </div>
        )}

        <div className="sw-disclaimer">
          <ha-icon className="sw-disclaimer-icon" icon="mdi:shield-alert-outline" />
          <span>{DISCLAIMER}</span>
        </div>
      </div>
    </ha-card>
  );
}

const STYLES = `
:host {
  display: block;
}
.sw-wrap {
  padding: 14px 16px 12px;
  font-family: var(--paper-font-body1_-_font-family, "Inter", system-ui, sans-serif);
  color: var(--primary-text-color, #e1e1e1);
}
.sw-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.sw-title-icon { color: var(--accent-color, #c6f432); font-size: 22px; }
.sw-title {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: 0.2px;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sw-pills { display: flex; gap: 8px; font-size: 12px; font-weight: 600; }
.sw-pill { white-space: nowrap; }
.sw-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 10px;
}
.sw-item {
  background: var(--secondary-background-color, rgba(255, 255, 255, 0.05));
  border-radius: 10px;
  border-left: 3px solid #888;
  padding: 10px 12px 11px;
  cursor: pointer;
  transition: transform 0.12s ease, background 0.12s ease;
  min-width: 0;
}
.sw-item:hover,
.sw-item:focus-visible {
  transform: translateY(-1px);
  background: var(--secondary-background-color, rgba(255, 255, 255, 0.09));
  outline: none;
}
.sw-item-head {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.sw-icon { flex: none; }
.sw-name {
  font-size: 13px;
  font-weight: 600;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sw-badge {
  flex: none;
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  border-radius: 6px;
  padding: 2px 6px;
}
.sw-werte {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 8px;
}
.sw-wert {
  display: inline-flex;
  align-items: baseline;
  gap: 3px;
  white-space: nowrap;
}
.sw-wert-zahl {
  font-size: 15px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.sw-wert-einheit {
  font-size: 10px;
  color: var(--secondary-text-color, #9a9aa2);
}
.sw-hinweis {
  margin-top: 6px;
  font-size: 11px;
  color: #ff9800;
}
.sw-nachricht {
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--secondary-text-color, #9a9aa2);
  white-space: pre-line; /* mehrere Meldungen stehen untereinander */
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.sw-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.sw-chip {
  font-size: 10.5px;
  font-weight: 600;
  border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.14));
  border-radius: 999px;
  padding: 2px 8px;
  color: var(--secondary-text-color, #b9b9c0);
  white-space: nowrap;
}
.sw-empty {
  font-size: 12.5px;
  color: var(--secondary-text-color, #9a9aa2);
  white-space: pre-line;
  padding: 8px 2px;
}
.sw-empty code {
  background: var(--secondary-background-color, rgba(255,255,255,0.08));
  border-radius: 4px;
  padding: 1px 4px;
}
.sw-disclaimer {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 12px;
  padding-top: 8px;
  border-top: 1px solid var(--divider-color, rgba(255, 255, 255, 0.08));
  font-size: 10.5px;
  color: var(--secondary-text-color, #9a9aa2);
}
.sw-disclaimer-icon { flex: none; color: #ff9800; }
`;
