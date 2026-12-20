const esc = (s) =>
  String(s ?? "–")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll('"', "&quot;");
const modes = { winter: "Téli zár", test: "Szimuláció", live: "Éles vezérlés" };
const tabs = ["Otthon", "Zónák", "Időzítés", "Időjárás", "Napló", "Beállítás"];
const icons = [
  "M3 11 12 3 21 11V21H15V14H9V21H3Z",
  "M12 2Q5 11 5 15A7 7 0 0 0 19 15Q19 11 12 2Z",
  "M3 6H21V21H3ZM3 10H21M7 3V7M17 3V7",
  "M6 15A4 4 0 0 1 6 7 A6 6 0 0 1 18 9 A3 3 0 0 1 18 15ZM8 18L7 21M13 18L12 21M18 18L17 21",
  "M4 20V14M12 20V4M20 20V9",
  "M3 7H8M12 7H21M3 17H12M16 17H21M8 5H12V9H8ZM12 15H16V19H12Z",
];
const icon = (i) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[i]}"/></svg>`;
class Panel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.tab = 0;
  }
  set hass(h) {
    this.h = h;
    if (this.isConnected && !this.s) this.send();
  }
  connectedCallback() {
    if (this.h) this.send();
    this.countdown = setInterval(() => this.clock(), 1000);
    this.timer = setInterval(() => {
      if (
        !this.dirty &&
        !this.shadowRoot.activeElement?.matches("input,select")
      )
        this.send();
    }, 8000);
  }
  disconnectedCallback() {
    clearInterval(this.timer);
    clearInterval(this.countdown);
  }
  clock() {
    const node = this.shadowRoot.querySelector("#remaining");
    if (!node || !this.s?.due) return;
    const seconds = Math.max(
      0,
      Math.ceil(
        (Date.parse(this.s.due) -
          Date.parse(this.s.now) -
          performance.now() +
          this.received) /
          1000,
      ),
    );
    node.textContent = seconds
      ? Math.floor(seconds / 60) +
        " perc " +
        String(seconds % 60).padStart(2, "0") +
        " mp"
      : "Állapotellenőrzés";
  }
  async send(op = "get", data = {}) {
    if (!this.h || (this.pending && op === "get")) return;
    const id = (this.pending = Symbol());
    try {
      const s = await this.h.callWS({
        type: "casa_irrigation/panel",
        op,
        data: { rev: this.s?.rev, ...data },
      });
      if (this.pending !== id || (op === "get" && this.dirty)) return;
      this.s = s;
      this.received = performance.now();
      this.dirty = false;
      this.c = structuredClone(s.cfg);
      if (op === "preview" || op === "run") this.tab = op === "run" ? 0 : 4;
      this.render();
    } catch (e) {
      if (op !== "get") {
        alert(e.message);
        if (op === "stop") this.dirty = false;
      } else
        this.shadowRoot.innerHTML =
          "<p>Kapcsolati hiba. A vezérlő állapota ismeretlen. Újrapróbálkozás…</p>";
    } finally {
      if (this.pending === id) this.pending = null;
    }
  }
  render() {
    const s = this.s,
      c = this.c,
      r = this.shadowRoot,
      z = c.zones,
      a = s.states,
      t = this.tab;
    const name = (i) => esc(s.names[i] || "Zóna"),
      active = Object.keys(a).filter((i) => a[i] === "on");
    const time = (x) => (x ? esc(x.slice(5, 16).replace("T", " · ")) : "–");
    const num = (key, label, min, max, v = c[key]) =>
      `<label>${label}<input type="number" required min="${min}" max="${max}" data-k="${key}" value="${v}"></label>`;
    const check = (key, label, v = c[key]) =>
      `<label><input type="checkbox" data-k="${key}" ${v ? "checked" : ""}>${label}</label>`;
    const select = (key, label, options) =>
      `<label>${label}<select data-k="${key}">${Object.entries(options)
        .map(
          ([v, n]) =>
            `<option value="${esc(v)}" ${c[key] === v ? "selected" : ""}>${esc(n)}</option>`,
        )
        .join("")}</select></label>`;
    const card = (title, body) =>
      `<section><small>${title}</small>${body}</section>`;
    const metric = (title, val, unit) =>
      card(title, `<strong>${esc(val)} <em>${unit}</em></strong>`);
    const list = (items) =>
      Object.fromEntries(["", ...items].map((i) => [i, i || "Nincs"]));
    const rows = s.history.filter(
      (x) => x.zone && x.at.slice(0, 7) === s.now.slice(0, 7),
    );
    const sum = (k) => rows.reduce((n, x) => n + x[k], 0);
    const buttons = `<button data-a="preview">Próbaszámítás</button>${s.cfg.mode === "live" ? '<button data-a="run">Teljes indítás</button>' : ""}`;
    const rain = s.rain_log || {};
    const days = Array.from({ length: 30 }, (_, j) =>
      new Date(Date.parse(s.now.slice(0, 10)) - (29 - j) * 86400000)
        .toISOString()
        .slice(0, 10),
    );
    const max = Math.max(1, ...days.map((d) => rain[d] || 0));
    const chart = card(
      "Napi esőelőrejelzések · 30 nap",
      `<div style="display:flex;align-items:end;gap:3px;height:80px">${days.map((d) => `<span title="${d} · ${rain[d] ?? "–"} mm" style="flex:1;background:${rain[d] == null ? "#334355" : "#35d6eb"};border-radius:3px;height:${2 + (76 * (rain[d] || 0)) / max}px"></span>`).join("")}</div><p>${days[0].slice(5)} – ${days[29].slice(5)} · Az első napi előrejelzés, nem mért csapadék. Szürke = nincs adat.</p>`,
    );
    const sections = [
      () => `<div class="grid">${metric("Hőmérséklet", s.temp, "°C") + metric("Páratartalom", s.humidity, "%")}</div>
 <section class="hero"><small>${active.length ? "Aktív zóna" : "Következő időpont"}</small><h2>${active.length ? active.map(name).join(", ") : s.cfg.mode === "winter" ? "Téli szünet" : s.next ? time(s.next) : "Nincs ismert időpont"}</h2>
 <p>${s.pending && s.cfg.mode === "winter" ? "Ellenőrizd a szelepet!" : s.due ? '<span id="remaining">Tervezett váltás ' + time(s.due) + "</span>" : s.cfg.mode === "winter" ? "Az öntözés szünetel." : s.decision[1]}</p>${buttons}</section>
 ${card("Zónák állapota", `<div class="dots">${z.map((x, j) => `<button title="${name(x.id)}" data-tab="1" class="${a[x.id]}">${s.numbers?.[x.id] ?? j + 1}</button>`).join("")}</div>`)}
 ${card("Mai előrejelzés", `<h3>${esc(s.forecast.precipitation)} mm · Öntözési arány ${esc(s.decision[0])}%</h3>${esc(s.decision[1])}`)}
 ${chart}${card("Legutóbbi esemény", esc(s.history[0]?.text || "Még nincs esemény."))}`,
      () => {
        const enabled = z.filter((x) => x.enabled);
        const total = enabled.reduce((sum, x) => sum + (x.minutes || 0), 0);
        const order = this.ordering;
        return `<div class="zbar"><div><strong>${enabled.length} / ${z.length} zóna</strong><span>Engedélyezve</span></div><div><strong>${total} perc</strong><span>Összes alapidő</span></div><button data-a="order" aria-pressed="${!!order}">${order ? "Vissza a zónákhoz" : "Öntözési sorrend"}</button></div>
        ${order ? '<div class="zhint">A program felülről lefelé halad. A nyilakkal változtathatsz a sorrenden. A kikapcsolt zónák kimaradnak.</div>' : ""}
        <div class="zoneList ${order ? "order" : ""}">${z
          .map((x, i) => {
            const n = s.numbers?.[x.id] ?? i + 1,
              title = esc(x.label?.trim() || s.names[x.id] || n + ". zóna");
            const state = a[x.id],
              open = this.openZone === x.id;
            const status =
              state === "on"
                ? "Öntözés folyamatban"
                : state !== "off"
                  ? "Nem elérhető"
                  : !x.enabled
                    ? "Kikapcsolva"
                    : s.cfg.mode === "winter"
                      ? "Téli szünet"
                      : "Készenlét";
            const summary = `<span class="zn">${String(order ? i + 1 : n).padStart(2, "0")}</span><span class="zt"><span>${title}</span><span class="zs"><i></i>${status}</span></span><span class="zm">${x.minutes ?? "–"} perc</span>`;
            return `<section class="zone ${state === "on" ? "watering" : state !== "off" ? "missing" : x.enabled ? "ready" : "muted"} ${open ? "opened" : ""}">
          ${
            order
              ? `<div class="zrow">${summary}<div class="arrows">${[-1, 1].map((d) => `<button data-move="${i}" data-dir="${d}" aria-label="${title} mozgatása ${d < 0 ? "fel" : "le"}" ${i + d < 0 || i + d >= z.length ? "disabled" : ""}>${d < 0 ? "↑" : "↓"}</button>`).join("")}</div></div>`
              : `<button class="zrow" data-edit="${i}" aria-expanded="${open}">${summary}<svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2"/></svg></button>
          <div class="zform" ${open ? "" : "hidden"}>
          <label>Saját név<input data-k="${i}.label" type="text" maxlength="80" placeholder="${name(x.id)}" value="${esc(x.label || "")}"></label>
          <div class="grid">${num(i + ".minutes", "Alapidő (perc)", 1, 60, x.minutes)}${num(i + ".flow", "Vízhozam (l/perc)", 0, 500, x.flow)}</div>
          ${check(i + ".enabled", "Zóna engedélyezése", x.enabled)}${check(i + ".adjust", "Időjárás szerinti időtartam", x.adjust)}
          ${s.cfg.mode === "live" ? `<button data-run="${i}" ${!x.enabled || s.busy ? "disabled" : ""}>Öntözés indítása</button>` : ""}</div>`
          }
          </section>`;
          })
          .join("")}</div>`;
      },
      () =>
        card(
          "Öntözési napok",
          `<div class="dots">${["H", "K", "Sze", "Cs", "P", "Szo", "V"].map((d, i) => `<button class="${c.days.includes(i) ? "on" : ""}" data-day="${i}">${d}</button>`).join("")}</div>${check("sun", "Indulás napkeltekor")}<label>Fix időpont napkelte helyett<input data-k="time" type="time" value="${esc(c.time)}"></label>${num("pause", "Szünet két zóna között (mp)", 10, 600)}<p>Naponta egy automatikus ciklus. Üres naplista esetén nincs automatikus indítás.</p>`,
        ) +
        card(
          "Mentett program",
          `<h3>${time(s.next)}</h3>${s.cfg.mode === "winter" ? "Téli zár aktív." : s.cfg.sun ? "Csak a következő ismert napkelte látszik." : modes[s.cfg.mode]}`,
        ),
      () =>
        `<div class="grid">${metric("Mai minimum", s.forecast.templow, "°C") + metric("Mai maximum", s.forecast.temperature, "°C")}</div>` +
        card(
          "Várható csapadék ma",
          `<h2>${esc(s.forecast.precipitation)} mm</h2>${esc(s.decision[1])}<p>${esc(s.weather_info)}</p>`,
        ) +
        card(
          "Tiltási határok",
          num("rain", "Napi eső legalább (mm)", 1, 50) +
            num("frost", "Aktuális vagy minimum legfeljebb (°C)", 2, 12) +
            `<p>Korrekció a napi maximum alapján<br>20 °C alatt 50% · 20–24,9 °C 75% · 25–31,9 °C 100% · 32 °C-tól 120%. Legfeljebb 60 perc zónánként.</p>`,
        ),
      () =>
        `<div class="grid">${metric("Havi terv¹", sum("minutes"), "perc") + metric("Becsült víz", rows.length && rows.every((x) => x.litres) ? sum("litres") : "–", "l")}</div><p>¹ Az elindított zónák tervezett ideje az elérhető naplóból. A megszakítások nincsenek levonva.</p>` +
        card(
          "Események",
          s.history
            .map(
              (x) => `<article><em>${time(x.at)}</em> ${esc(x.text)}</article>`,
            )
            .join("") || "Még nincs esemény.",
        ),
      () =>
        card(
          "Üzemmód",
          select(
            "mode",
            "Vezérlés",
            this.h.demo ? { winter: modes.winter, test: modes.test } : modes,
          ) +
            `<p>A téli zár csak ennek a panelnek az indításait tiltja. A Rain Bird, Apple Otthon és más automatizálások külön működnek.</p>`,
        ) +
        card(
          "Zónanevek",
          `<button data-a="names">Nevek keresése</button><p>A legutóbbi kereséskor ${s.found ?? 0} zónához találtam nevet a műszerfalon. A saját név felülírja az automatikusat. Töröld a mező tartalmát az automatikus névhez.</p>`,
        ) +
        card(
          "Kapcsolatok",
          select(
            "sensor",
            "Esőérzékelő · on = esik",
            list([
              ...new Set([
                c.sensor,
                ...Object.keys(this.h.states).filter((k) =>
                  k.startsWith("binary_sensor."),
                ),
              ]),
            ]),
          ) +
            select(
              "notify",
              "Telefonos értesítések",
              list([
                c.notify,
                ...Object.keys(this.h.services.notify || {}).filter((k) =>
                  k.startsWith("mobile_app_"),
                ),
              ]),
            ),
        ) +
        card(
          "Rain Bird zónavezérlés",
          '<div class="row">Rain Bird <b>v0.1.5</b></div>',
        ),
    ];
    const scroll = r.querySelector("main")?.scrollTop || 0;
    r.innerHTML = `<style>:host{display:block;height:100dvh;overflow:auto;background:radial-gradient(ellipse at 75% 0,#103338,transparent 55%),#080f1c;color:#f0f7ff;font:15px/1.5 system-ui;--mint:#44ebbc;color-scheme:dark}*{box-sizing:border-box}main,nav,.tools{margin:auto;max-width:820px}main{padding:22px 16px 180px}header,.row,.dots,nav,.tools{display:flex;align-items:center;gap:10px}header{margin-bottom:24px}header button{background:none;color:white;padding:2px;font-size:22px}h1,h2,h3{margin:4px 0;line-height:1.2}h1{font-size:clamp(18px,4vw,27px)}h2{font-size:28px}b{margin-left:auto;background:#103831;color:var(--mint);padding:6px 10px;border-radius:20px;font-size:12px}small{display:block;text-transform:uppercase;letter-spacing:1.6px;color:#a6bad1;font:600 11px/1.5 system-ui;margin-bottom:9px}header small{color:var(--mint);margin:0}section{border:1px solid #263648;background:#141e30;padding:18px;border-radius:21px;min-width:0;overflow-wrap:anywhere}.hero{background:radial-gradient(circle at 95% -10%,#146660,transparent 60%),#102531;border-color:#235654}.content,.grid{display:grid;grid-template-columns:minmax(0,1fr);gap:13px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}strong{font-size:clamp(25px,6vw,41px);font-variant-numeric:tabular-nums}em,p{font-style:normal;color:#a7bbce;font-size:14px}em{color:#69d7ee;margin-right:6px}.dots{gap:6px;flex-wrap:wrap}.dots button{flex:1;padding:2px;min-width:28px;background:#23334a;color:#c3d6e5}.dots .on,button{background:var(--mint);color:#082522}.warn,.dots .unavailable,.dots .unknown{color:#ffb59e}button,input,select{min-height:42px;border:0;border-radius:12px;font:600 14px system-ui;cursor:pointer;padding:9px 13px;max-width:100%}button:disabled{opacity:.45;cursor:default}button+button{margin-left:3px}input,select{background:#0b1524;color:white;border:1px solid #334661;display:block;width:100%;margin-top:5px}input[type=checkbox]{display:inline-block;width:19px;min-height:19px;vertical-align:middle;margin:0 7px 0 0;accent-color:var(--mint)}label{display:block;margin:12px 0;color:#ccdeea;font-size:14px}article{padding:12px 0;border-top:1px solid #293445}footer{position:fixed;inset:auto 0 0;background:#101a29fa;border-top:1px solid #2b3b4e;padding-bottom:env(safe-area-inset-bottom)}nav{gap:0}nav button{background:none;color:#95aac1;padding:9px 0 14px;font-size:clamp(10px,2.55vw,13px);flex:1;margin:0;border-radius:0;border-top:2px solid transparent}svg{display:block;margin:0 auto 5px;width:23px}.chosen{color:var(--mint);border-color:currentColor}.tools{justify-content:space-between;padding:9px 15px}.stop{background:#41242e;color:#ffb4af}@media(min-width:700px){section{padding:23px}}@media(max-width:420px){section{padding:14px}small{letter-spacing:1px}.dots{gap:3px}.dots button{margin:0}main{padding-inline:11px}}:host{container-type:inline-size}
#wrap{height:100%;display:flex;flex-direction:column}
main{width:100%;flex:1;min-height:0;overflow-y:auto;padding-bottom:24px;max-width:1000px;scroll-padding-bottom:16px}
footer{position:static;flex:none}
.tools,nav{max-width:1000px}
.zbar,.zrow,.arrows,.zs{display:flex;align-items:center}
.zbar{gap:26px;margin:0 2px 6px}
.zbar strong{font-size:20px;display:block}
.zbar span,.zhint{color:#a7bbce;font-size:13px}
.zbar button,.arrows button{background:#183338;color:var(--mint);border:1px solid #295557}
.zbar button{margin-left:auto}
.zoneList{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start;gap:12px}
.zoneList.order{grid-template-columns:minmax(0,1fr);gap:7px}
.zone{padding:0;overflow:hidden;border-radius:17px;background:linear-gradient(115deg,#162336,#111c2c)}
.zone:hover,.zone.opened{border-color:#397171}
.zrow{width:100%;background:transparent;text-align:left;color:#edf6ff;gap:14px;padding:17px;min-height:84px;font:inherit;border-radius:16px}
.zrow:focus-visible{outline:2px solid var(--mint);outline-offset:-3px}
.zrow svg{margin:0;width:18px;height:18px;color:#99b2c5;flex:none}
.opened svg{transform:rotate(180deg)}
.zn{display:grid;place-items:center;flex:none;width:43px;height:43px;background:#13383b;color:#62e8c1;border-radius:14px;font-weight:650;font-size:16px}
.zt{flex:1;min-width:0;font-size:17px;font-weight:600;line-height:1.35}
.zs{font-size:12px;color:#a6bfd3;gap:6px;margin-top:5px;font-weight:400}
.zs i{width:7px;height:7px;border-radius:50%;background:#79bada}
.watering i{background:var(--mint);box-shadow:0 0 8px #48e4bb}
.missing i{background:#ffaf73}.muted i{background:#8091a6}
.muted .zn,.muted .zm{background:#253140;color:#9daabd}
.zm{font-size:14px;font-weight:600;color:#c4d6eb;white-space:nowrap}
.zform{padding:0 18px 14px;border-top:1px solid #293849}
.zform label{margin:10px 0}
.zform .grid label{margin:0 0 6px}
.zform input[type=checkbox]{appearance:none;width:36px;height:21px;padding:3px;border:0;border-radius:18px;background:#425469}
.zform input[type=checkbox]:before{display:block;content:"";background:white;border-radius:50%;width:15px;height:15px}
.zform input:checked{background:#11896e}
.zform input:checked:before{transform:translateX(15px)}
.order .zrow{padding:6px 12px;min-height:62px}
.arrows{gap:4px}.arrows button{font-size:20px;padding:4px;width:40px;margin:0}
@container(max-width:740px){.zoneList{grid-template-columns:minmax(0,1fr);gap:8px}.zrow{padding:12px;gap:9px;min-height:66px}.zt{font-size:15px}.zm{font-size:13px}.zn{width:35px;height:35px;font-size:14px}.zbar{gap:12px;flex-wrap:wrap}.zbar strong{font-size:16px}.zbar span{font-size:11px}.zbar button{font-size:12px;padding:7px}.order .zm{display:none}.zbar{margin-bottom:0}.zrow svg{width:15px}}
</style><div id="wrap"><main><header><button data-a="menu" aria-label="Menü">☰</button><img width="38" height="38" alt="" src="/casa-irrigation-assets/icon.png?v=0.1.5"><div><small>${this.h.demo ? "DEMÓ" : "v0.1.5"}</small><h1>${t ? tabs[t] : "Rain Bird zónavezérlés"}</h1></div><b>${modes[s.cfg.mode]}</b></header>
 ${Object.values(a).some((v) => !["on", "off"].includes(v)) ? '<p class="warn">Van elérhetetlen zóna. Indítás tiltva.</p>' : ""}
 <div class="content">${sections[t]()}</div></main>
 <footer><div class="tools"><button data-a="stop" class="stop">■ Leállítás és zár</button><button data-a="save" ${this.dirty ? "" : "disabled"}>Mentés</button></div><nav>${tabs.map((x, i) => `<button data-tab="${i}" class="${i === t ? "chosen" : ""}">${icon(i)}${x}</button>`).join("")}</nav></footer></div>`;
    r.querySelector("main").scrollTop = scroll;
    this.clock();
    r.querySelector("#wrap").oninput = (e) => {
      const el = e.target,
        k = el.dataset.k;
      if (!k) return;
      const v =
        el.type === "checkbox"
          ? el.checked
          : el.type === "number"
            ? el.valueAsNumber
            : el.value;
      if (k.includes(".")) {
        let [i, key] = k.split(".");
        z[i][key] = v;
        if (key === "enabled") {
          this.dirty = true;
          this.render();
          return;
        }
        if (key === "minutes") {
          el.closest("section").querySelector(".zm").textContent =
            (Number.isFinite(v) ? v : "–") + " perc";
          r.querySelector(".zbar div:nth-child(2) strong").textContent =
            z.reduce((n, x) => n + (x.enabled ? x.minutes || 0 : 0), 0) +
            " perc";
        }
      } else c[k] = v;
      this.dirty = true;
      r.querySelector("[data-a=save]").disabled = false;
    };
    r.querySelector("#wrap").onclick = (e) => {
      const el = e.target.closest("button");
      if (!el) return;
      const { tab, day, a, run } = el.dataset;
      if (a === "menu")
        return this.dispatchEvent(
          new CustomEvent("hass-toggle-menu", {
            bubbles: true,
            composed: true,
          }),
        );
      if (a === "stop") return this.send("stop");
      if (tab != null) {
        this.tab = Number(tab);
        this.render();
        r.querySelector("main").scrollTop = 0;
        return;
      }
      if (day != null) {
        let d = +day;
        c.days = c.days.includes(d)
          ? c.days.filter((n) => n !== d)
          : c.days.concat(d);
        this.dirty = true;
        this.render();
        return;
      }
      if (a === "order") {
        this.ordering = !this.ordering;
        this.openZone = null;
        this.render();
        return;
      }
      if (el.dataset.edit != null) {
        const id = z[+el.dataset.edit].id;
        this.openZone = this.openZone === id ? null : id;
        this.render();
        const row = r.querySelector('[data-edit="' + el.dataset.edit + '"]');
        row.closest("section").scrollIntoView({ block: "nearest" });
        return;
      }
      if (el.dataset.move != null) {
        const i = +el.dataset.move,
          to = i + Number(el.dataset.dir);
        if (to < 0 || to >= z.length) return;
        z.splice(to, 0, z.splice(i, 1)[0]);
        this.dirty = true;
        this.render();
        return;
      }
      if (a === "save") {
        const bad = z.find(
          (x) =>
            !Number.isInteger(x.minutes) ||
            x.minutes < 1 ||
            x.minutes > 60 ||
            !Number.isInteger(x.flow) ||
            x.flow < 0 ||
            x.flow > 500,
        );
        if (bad) {
          this.tab = 1;
          this.openZone = bad.id;
          this.ordering = false;
          this.render();
          r.querySelector(".opened input:invalid")?.reportValidity();
          return;
        }
        for (let input of r.querySelectorAll("input"))
          if (!input.reportValidity()) return;
        if (
          c.mode === "live" &&
          !confirm(
            "Éles vezérlés engedélyezése? A gyári időzítések legyenek kikapcsolva.",
          )
        )
          return;
        return this.send("save", {
          cfg: c,
          confirm: c.mode === "live" ? "LIVE" : "",
        });
      }
      if (this.dirty) return alert("Előbb mentsd a beállításokat.");
      if (a === "names") return this.send("names");
      if (a === "preview") return this.send("preview");
      if (
        (run != null || a === "run") &&
        confirm("Valódi öntözés indulhat. Indítod?")
      )
        this.send("run", {
          zone: run != null ? z[+run].id : "",
          confirm: "RUN",
        });
    };
  }
}
if (!customElements.get("casa-irrigation-panel"))
  customElements.define("casa-irrigation-panel", Panel);
