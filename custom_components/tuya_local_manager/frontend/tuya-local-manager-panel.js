// Tuya Local Manager panel – plain web component, no build step.
const DOMAIN = "tuya_local_manager";

const STATE_LABEL = {
  ok: ["✔", "Lokaal OK", "ok"],
  error: ["✖", "Test mislukt", "err"],
  found: ["●", "IP gevonden, nog niet getest", "found"],
  sleepy: ["🔋", "Batterij/slapend – zelden lokaal", "muted"],
  sub: ["⛓", "Sub-device (via gateway)", "muted"],
  unknown: ["?", "Niet gezien op LAN", "warn"],
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

class TuyaLocalManagerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._devices = [];
    this._status = null;
    this._filter = "all";
    this._search = "";
    this._revealed = new Set();
    this._expanded = new Set();
    this._busy = new Set();
    this._message = "";
    this._loaded = false;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loaded) {
      this._loaded = true;
      this._load(false);
    }
  }

  set narrow(v) {
    this._narrow = v;
    this._render();
  }

  async _ws(type, extra = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, ...extra });
  }

  async _load(refresh) {
    this._setMsg(refresh ? "Cloudgegevens vernieuwen…" : "Laden…");
    try {
      const res = await this._ws("devices", { refresh });
      this._devices = res.devices;
      this._status = res.status;
      this._setMsg("");
    } catch (e) {
      this._setMsg("Fout: " + (e.message || e.code || e), true);
    }
    this._render();
  }

  async _scan() {
    this._busy.add("scan");
    this._setMsg("LAN scannen (12 s)… apparaten sturen elke ~5 s een broadcast.");
    this._render();
    try {
      await this._ws("scan", { seconds: 12 });
    } catch (e) {
      this._setMsg("Scan fout: " + (e.message || e), true);
    }
    this._busy.delete("scan");
    await this._load(false);
  }

  async _probe(id) {
    this._busy.add(id);
    this._render();
    try {
      const r = await this._ws("probe", { device_id: id });
      this._expanded.add(id);
      if (!r.ok) this._setMsg(`Test ${this._name(id)}: ${r.error}`, true);
      else this._setMsg(`Test ${this._name(id)}: OK (v${r.version}, ${r.ms} ms)`);
    } catch (e) {
      this._setMsg("Test fout: " + (e.message || e), true);
    }
    this._busy.delete(id);
    await this._load(false);
  }

  async _probeAll() {
    const targets = this._devices.filter((d) => d.local.ip && d.local_key);
    for (const d of targets) {
      this._setMsg(`Testen: ${d.name} (${targets.indexOf(d) + 1}/${targets.length})`);
      this._busy.add(d.id);
      this._render();
      try {
        await this._ws("probe", { device_id: d.id });
      } catch (e) {
        /* shown per row after reload */
      }
      this._busy.delete(d.id);
    }
    await this._load(false);
    const ok = this._devices.filter((d) => d.local.state === "ok").length;
    this._setMsg(`Klaar: ${ok} van ${targets.length} geteste apparaten antwoorden lokaal.`);
  }

  async _setIp(id) {
    const d = this._devices.find((x) => x.id === id);
    const ip = prompt(`LAN-IP voor ${d.name} (leeg = automatisch):`, d.local.manual_ip || d.local.ip || "");
    if (ip === null) return;
    await this._ws("set_ip", { device_id: id, ip });
    await this._load(false);
  }

  async _export() {
    try {
      const data = await this._ws("export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "tuya-devices.json";
      a.click();
      URL.revokeObjectURL(a.href);
      this._setMsg("Export bevat local keys – bewaar het bestand veilig.");
    } catch (e) {
      this._setMsg("Export fout: " + (e.message || e), true);
    }
  }

  _copy(text, what) {
    navigator.clipboard?.writeText(text).then(
      () => this._setMsg(`${what} gekopieerd.`),
      () => this._setMsg("Kopiëren niet toegestaan door de browser.", true)
    );
  }

  _copyConfig(id) {
    const d = this._devices.find((x) => x.id === id);
    const cfg = {
      name: d.name,
      device_id: d.id,
      local_key: d.local_key,
      host: d.local.ip || "",
      protocol_version: d.local.version || "auto",
      dps: Object.fromEntries(Object.entries(d.dps).map(([k, v]) => [k, v.code])),
    };
    this._copy(JSON.stringify(cfg, null, 2), "Config");
  }

  _name(id) {
    return this._devices.find((d) => d.id === id)?.name || id;
  }

  _setMsg(text, error = false) {
    this._message = text;
    this._messageError = error;
    this._render();
  }

  _visible() {
    const q = this._search.toLowerCase();
    return this._devices.filter((d) => {
      if (q && !`${d.name} ${d.id} ${d.product_name} ${d.local.ip || ""}`.toLowerCase().includes(q)) return false;
      const s = d.local.state;
      if (this._filter === "ok") return s === "ok";
      if (this._filter === "problems") return s !== "ok" && s !== "sleepy" && s !== "sub";
      return true;
    });
  }

  _row(d) {
    const [icon, label, cls] = STATE_LABEL[d.local.state] || STATE_LABEL.unknown;
    const key = d.local_key
      ? this._revealed.has(d.id)
        ? `<code>${esc(d.local_key)}</code>`
        : `<code>••••••••••</code>`
      : `<span class="muted">—</span>`;
    const busy = this._busy.has(d.id);
    const seen =
      d.local.last_seen_ago != null ? `<div class="sub">gezien ${this._ago(d.local.last_seen_ago)}</div>` : "";
    const manual = d.local.manual_ip ? ` <span class="tag">manueel</span>` : "";
    const exp = this._expanded.has(d.id);
    return `
      <tr class="${exp ? "open" : ""}">
        <td>
          <button class="link" data-act="expand" data-id="${d.id}">${exp ? "▾" : "▸"}</button>
          <b>${esc(d.name)}</b>
          <div class="sub">${esc(d.product_name || "")} · ${esc(d.category)}</div>
        </td>
        <td><span class="dot ${d.online ? "on" : "off"}"></span>${d.online ? "online" : "offline"}</td>
        <td><code class="id" title="Kopieer" data-act="copy-id" data-id="${d.id}">${esc(d.id)}</code></td>
        <td class="nowrap">${key}
          ${d.local_key ? `<button class="icon" title="Toon/verberg" data-act="reveal" data-id="${d.id}">👁</button>
          <button class="icon" title="Kopieer" data-act="copy-key" data-id="${d.id}">⧉</button>` : ""}
        </td>
        <td class="nowrap">${d.local.ip ? `<code>${esc(d.local.ip)}</code>${manual}` : `<span class="muted">—</span>`}
          <button class="icon" title="IP manueel instellen" data-act="ip" data-id="${d.id}">✎</button>${seen}</td>
        <td>${d.local.version ? esc(d.local.version) : `<span class="muted">?</span>`}</td>
        <td><span class="state ${cls}" title="${esc(label)}">${icon} ${esc(label)}</span></td>
        <td class="nowrap">
          <button data-act="probe" data-id="${d.id}" ${busy || !d.local.ip ? "disabled" : ""}>${busy ? "…" : "Test lokaal"}</button>
          <button data-act="config" data-id="${d.id}" ${d.local_key ? "" : "disabled"}>Kopieer config</button>
        </td>
      </tr>
      ${exp ? `<tr class="detail"><td colspan="8">${this._detail(d)}</td></tr>` : ""}`;
  }

  _detail(d) {
    const p = d.local.probe || {};
    const dpRows = Object.entries(d.dps)
      .map(
        ([id, v]) =>
          `<tr><td>${esc(id)}</td><td><code>${esc(v.code)}</code></td><td>${esc(v.type)}</td>
           <td>${esc(JSON.stringify(d.status[v.code] ?? ""))}</td>
           <td>${p.dps ? esc(JSON.stringify(p.dps[id] ?? "")) : ""}</td></tr>`
      )
      .join("");
    const probeTxt = p.at
      ? p.ok
        ? `<span class="state ok">✔ OK</span> versie ${esc(p.version)}, ${esc(p.ms)} ms`
        : `<span class="state err">✖ ${esc(p.error)}</span>`
      : "nog niet getest";
    return `
      <div class="grid">
        <div><b>Laatste test:</b> ${probeTxt}</div>
        <div><b>Cloud-IP (publiek):</b> ${esc(d.cloud_ip || "—")}</div>
        <div><b>Product ID:</b> <code>${esc(d.product_id)}</code></div>
        <div><b>Tuya meldt lokale ondersteuning:</b> ${d.support_local ? "ja" : "nee/onbekend"}</div>
        ${d.sub ? `<div><b>Node ID:</b> <code>${esc(d.node_id || "")}</code> (bediening via gateway)</div>` : ""}
      </div>
      ${
        dpRows
          ? `<table class="dps"><thead><tr><th>DP</th><th>Code</th><th>Type</th><th>Cloud-waarde</th><th>Lokale waarde</th></tr></thead><tbody>${dpRows}</tbody></table>`
          : `<p class="muted">Geen DP-mapping van de cloud ontvangen. Na een geslaagde lokale test zie je de ruwe DP's: ${esc(JSON.stringify(p.dps || {}))}</p>`
      }`;
  }

  _ago(s) {
    if (s < 90) return `${s}s geleden`;
    if (s < 5400) return `${Math.round(s / 60)} min geleden`;
    if (s < 172800) return `${Math.round(s / 3600)} u geleden`;
    return `${Math.round(s / 86400)} d geleden`;
  }

  _render() {
    if (!this.shadowRoot) return;
    const vis = this._visible();
    const count = (s) => this._devices.filter((d) => d.local.state === s).length;
    const st = this._status;
    const portWarn =
      st && Object.keys(st.port_errors || {}).length
        ? `<div class="msg err">UDP-poorten bezet: ${esc(Object.entries(st.port_errors).map(([p, e]) => `${p} (${e})`).join(", "))}. Draait localtuya of tuya-local al? Discovery werkt dan beperkt; je kan IP's manueel invullen.</div>`
        : "";
    const searchFocused = this.shadowRoot.activeElement?.id === "search";
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="toolbar">
        ${this._narrow ? `<ha-menu-button></ha-menu-button>` : ""}
        <h1>Tuya Local</h1>
        <span class="grow"></span>
        <button data-act="refresh">Vernieuw cloud</button>
        <button data-act="scan" ${this._busy.has("scan") ? "disabled" : ""}>Scan LAN</button>
        <button data-act="probe-all">Test alles</button>
        <button data-act="export">Exporteer JSON</button>
      </div>
      <div class="content">
        <div class="summary">
          <span><b>${this._devices.length}</b> apparaten</span>
          <span class="state ok">✔ ${count("ok")} lokaal OK</span>
          <span class="state found">● ${count("found")} IP gevonden</span>
          <span class="state err">✖ ${count("error")} mislukt</span>
          <span class="state warn">? ${count("unknown")} niet gezien</span>
          <span class="state muted">🔋 ${count("sleepy")} slapend</span>
          ${st ? `<span class="muted">bron: ${st.source === "qr" ? "eigen login" : "Tuya-integratie"} · ${st.discovered} broadcasts gezien</span>` : ""}
        </div>
        ${portWarn}
        ${this._message ? `<div class="msg ${this._messageError ? "err" : ""}">${esc(this._message)}</div>` : ""}
        <div class="filters">
          <input id="search" placeholder="Zoek naam, ID, IP…" value="${esc(this._search)}">
          ${["all:Alles", "ok:Lokaal OK", "problems:Problemen"]
            .map((f) => {
              const [k, l] = f.split(":");
              return `<button class="chip ${this._filter === k ? "sel" : ""}" data-act="filter" data-id="${k}">${l}</button>`;
            })
            .join("")}
        </div>
        <div class="tablewrap">
          <table class="main">
            <thead><tr><th>Apparaat</th><th>Cloud</th><th>Device ID</th><th>Local key</th><th>LAN-IP</th><th>Protocol</th><th>Lokaal</th><th></th></tr></thead>
            <tbody>${vis.map((d) => this._row(d)).join("") || `<tr><td colspan="8" class="muted">Geen apparaten.</td></tr>`}</tbody>
          </table>
        </div>
        <p class="muted foot">Local keys veranderen wanneer je een apparaat opnieuw koppelt in de app. Vernieuw dan de cloudgegevens.</p>
      </div>`;
    const search = this.shadowRoot.getElementById("search");
    search.addEventListener("input", (e) => {
      this._search = e.target.value;
      const pos = e.target.selectionStart;
      this._render();
      const s = this.shadowRoot.getElementById("search");
      s.focus();
      s.setSelectionRange(pos, pos);
    });
    if (searchFocused) search.focus();
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
    this.shadowRoot.querySelectorAll("[data-act]").forEach((el) =>
      el.addEventListener("click", () => this._action(el.dataset.act, el.dataset.id))
    );
  }

  _action(act, id) {
    const d = this._devices.find((x) => x.id === id);
    switch (act) {
      case "refresh":
        return this._load(true);
      case "scan":
        return this._scan();
      case "probe-all":
        return this._probeAll();
      case "export":
        return this._export();
      case "filter":
        this._filter = id;
        return this._render();
      case "expand":
        this._expanded.has(id) ? this._expanded.delete(id) : this._expanded.add(id);
        return this._render();
      case "reveal":
        this._revealed.has(id) ? this._revealed.delete(id) : this._revealed.add(id);
        return this._render();
      case "copy-key":
        return this._copy(d.local_key, "Local key");
      case "copy-id":
        return this._copy(d.id, "Device ID");
      case "ip":
        return this._setIp(id);
      case "probe":
        return this._probe(id);
      case "config":
        return this._copyConfig(id);
    }
  }
}

const STYLE = `
  :host { display:block; background:var(--primary-background-color); color:var(--primary-text-color);
    font-family:var(--paper-font-body1_-_font-family, Roboto, sans-serif); min-height:100vh; }
  .toolbar { display:flex; align-items:center; gap:8px; flex-wrap:wrap; padding:8px 16px; min-height:56px; box-sizing:border-box;
    background:var(--app-header-background-color, var(--primary-color)); color:var(--app-header-text-color, #fff); }
  .toolbar h1 { font-size:20px; font-weight:400; margin:0; }
  .toolbar button { background:rgba(255,255,255,.15); color:inherit; border:1px solid rgba(255,255,255,.35); }
  .grow { flex:1; }
  .content { padding:16px; }
  button { font:inherit; font-size:13px; padding:6px 10px; border-radius:6px; cursor:pointer;
    border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); }
  button:disabled { opacity:.45; cursor:default; }
  button.icon { padding:2px 5px; border:none; background:none; font-size:14px; }
  button.link { border:none; background:none; padding:0 4px 0 0; color:var(--primary-color); }
  .summary { display:flex; flex-wrap:wrap; gap:14px; align-items:center; margin-bottom:12px; font-size:14px; }
  .msg { padding:8px 12px; border-radius:6px; margin-bottom:12px; background:var(--card-background-color);
    border-left:4px solid var(--primary-color); }
  .msg.err { border-left-color:var(--error-color, #db4437); }
  .filters { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px; }
  #search { flex:1; min-width:180px; padding:7px 10px; border-radius:6px; border:1px solid var(--divider-color);
    background:var(--card-background-color); color:var(--primary-text-color); font:inherit; }
  .chip.sel { background:var(--primary-color); color:var(--text-primary-color, #fff); border-color:var(--primary-color); }
  .tablewrap { overflow-x:auto; background:var(--card-background-color); border-radius:var(--ha-card-border-radius, 12px);
    box-shadow:var(--ha-card-box-shadow, 0 1px 2px rgba(0,0,0,.15)); }
  table.main { width:100%; border-collapse:collapse; font-size:13px; }
  table.main th { text-align:left; padding:10px 8px; border-bottom:1px solid var(--divider-color); font-weight:500;
    color:var(--secondary-text-color); white-space:nowrap; }
  table.main td { padding:8px; border-bottom:1px solid var(--divider-color); vertical-align:top; }
  tr.open td { border-bottom:none; }
  tr.detail td { background:var(--secondary-background-color); }
  .sub { font-size:11px; color:var(--secondary-text-color); margin-top:2px; }
  .nowrap { white-space:nowrap; }
  code { font-family:ui-monospace, Menlo, Consolas, monospace; font-size:12px; }
  code.id { cursor:copy; }
  .muted { color:var(--secondary-text-color); }
  .tag { font-size:10px; padding:1px 5px; border-radius:4px; background:var(--secondary-background-color); }
  .dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; }
  .dot.on { background:var(--success-color, #43a047); } .dot.off { background:var(--disabled-text-color, #999); }
  .state { white-space:nowrap; }
  .state.ok { color:var(--success-color, #2e7d32); } .state.err { color:var(--error-color, #c62828); }
  .state.found { color:var(--info-color, #1e88e5); } .state.warn { color:var(--warning-color, #ef6c00); }
  .state.muted { color:var(--secondary-text-color); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:6px 16px; margin-bottom:10px; }
  table.dps { border-collapse:collapse; font-size:12px; }
  table.dps th, table.dps td { padding:3px 10px 3px 0; text-align:left; border:none; }
  .foot { font-size:12px; margin-top:12px; }
`;

customElements.define("tuya-local-manager-panel", TuyaLocalManagerPanel);
