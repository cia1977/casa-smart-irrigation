const esc = (s) =>
  String(s ?? "–")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll('"', "&quot;");
const fmt = new Intl.NumberFormat("hu-HU", { maximumFractionDigits: 2 });
const reading = (v) =>
  v == null || v === "" || !Number.isFinite(Number(v))
    ? "–"
    : fmt.format(Number(v));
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
    // On a direct page load HA can set hass before customElements.define().
    // Remove the own property so future updates reach the prototype setter.
    if (Object.prototype.hasOwnProperty.call(this, "hass")) {
      this.h = this.hass;
      delete this.hass;
    }
  }
  set hass(h) {
    this.h = h;
    this.loadBackdrop();
    if (this.isConnected && !this.s) this.send();
  }
  async loadBackdrop() {
    if (!this.isConnected || !this.h || this.h.demo || this.backgroundStarted)
      return;
    this.backgroundStarted = true;
    const h = this.h;
    const isHeating = (value) =>
      /futesi[-_ ]*statisztika|heating[-_ ]*statistics/i.test(
        String(value || "")
          .normalize("NFD")
          .replace(/[\u0300-\u036f]/g, ""),
      );
    try {
      const paths = new Set(
        Object.entries(h.panels || {})
          .filter(([id, p]) => isHeating(p.title) || isHeating(id))
          .map(([id, p]) => p.url_path || id),
      );
      if (!paths.size) {
        const list = await h
          .callWS({ type: "lovelace/dashboards/list" })
          .catch(() => []);
        if (Array.isArray(list))
          for (const board of list)
            if (isHeating(board.title) || isHeating(board.url_path))
              paths.add(board.url_path);
      }
      paths.add(null);
      for (const path of paths) {
        const doc = await h
          .callWS({ type: "lovelace/config", url_path: path })
          .catch(() => null);
        if (!Array.isArray(doc?.views)) continue;
        const view = doc.views.find(
          (v) =>
            isHeating(v.title) ||
            isHeating(v.path) ||
            JSON.stringify(v).includes("custom:heating-statistics-card"),
        );
        const bg =
          (view || (path ? doc.views[0] : null))?.background || doc.background;
        if (!bg) continue;
        let src =
          typeof bg === "string" ? bg : bg.image?.media_content_id || bg.image;
        if (typeof src !== "string") continue;
        if (src.startsWith("media-source://")) {
          const id = src.match(
            /^media-source:\/\/image\/(image\.[a-z0-9_]+)$/,
          )?.[1];
          src = id
            ? h.states[id]?.attributes.entity_picture
            : (
                await h.callWS({
                  type: "media_source/resolve_media",
                  media_content_id: src,
                })
              ).url;
        }
        if (!src) continue;
        const style = this.style;
        if (typeof bg === "string" && CSS.supports("background", src)) {
          style.setProperty("--rb-wall", src);
        } else {
          const url = new URL(src, document.baseURI);
          if (!["https:", "http:"].includes(url.protocol)) continue;
          const img = new Image();
          img.src = url.href;
          await img.decode();
          style.setProperty(
            "--rb-wall",
            "url(" + JSON.stringify(url.href) + ")",
          );
        }
        style.setProperty("--rb-position", bg.alignment || "center");
        if (typeof bg.opacity === "number")
          style.setProperty(
            "--rb-opacity",
            Math.max(0, Math.min(100, bg.opacity)) / 100,
          );
        return;
      }
    } catch {
      /* Keep the theme background when the dashboard is unavailable. */
    }
  }
  connectedCallback() {
    this.loadBackdrop();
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
    this.backgroundStarted = false;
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
    const bar = this.shadowRoot.querySelector("#elapsed");
    if (bar) bar.value = Math.max(0, bar.max - seconds);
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
    const estimate = (id) => {
      const row = s.estimates?.[id];
      if (!row) return "Nincs becslés";
      return row[0]
        ? row[0] + " perc · " + esc(row[1])
        : "Kimarad · " + esc(row[1]);
    };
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
      card(title, `<strong>${reading(val)} <em>${unit}</em></strong>`);
    const list = (items) =>
      Object.fromEntries(["", ...items].map((i) => [i, i || "Nincs"]));
    const plan = s.plan || [];
    const nextZone = (id) => {
      for (const day of plan) {
        const slot = day.slots.find(v => !v.past && !day.held && v.zones.includes(id));
        if (slot) return day.day.slice(5) + " · " + slot.start;
      }
      return "–";
    };
    const agenda = () => card("Hét nap · mentett program", plan.map(day =>
      `<article><b>${new Date(day.day+"T12:00").toLocaleDateString("hu-HU",{weekday:"short",month:"short",day:"numeric"})}</b>
      ${day.held ? " · Halasztva" : s.cfg.mode === "winter" ? " · Téli zár" : ""}
      ${day.slots.map(v => `<div class="agenda ${day.held || v.past || s.cfg.mode==="winter" ? "dim":""}"><b>${esc(v.start)}</b><span>${v.zones.map(name).join(", ")}</span></div>`).join("") || " · Pihenőnap"}</article>`).join("") +
      "<p>A kör kezdete látható. A tényleges sorrendet az időjárás és a szünetek is módosítják.</p>");
    const stats = () => {
      const today = s.now.slice(0,10), mon = new Date(today);
      mon.setUTCDate(mon.getUTCDate() - (mon.getUTCDay()+6)%7);
      return ["Ma","Ezen a héten","Ebben a hónapban"].map((title,i)=>{
        const from = [today,mon.toISOString().slice(0,10),today.slice(0,8)+"01"][i];
        const rows = s.history.filter(x=>x.kind==="end" && x.zone && x.at>=from);
        const sum = (arr,key) => arr.reduce((n,x)=>n+x[key],0);
        const complete = rows.filter(x=>x.final);
        const delta = complete.length && complete.every(x=>x.saved!=null) ? sum(complete,"saved") : null;
        return card(title,`<h2>${sum(rows,"minutes")} perc · ${rows.length && rows.every(x=>x.litres!=null) ? reading(sum(rows,"litres")) : "–"} l</h2>
          ${delta<0?"Többlet":"Megtakarítás"} az alapidőhöz képest · ${delta==null?"–":reading(Math.abs(delta))} l`);
      }).join("") + "<p>Befejezett szakaszok a naplóból. A vízhozam alapján becsült érték. Az eltérés csak teljes zónaöntözésekre vonatkozik.</p>";
    };
    const info = s.device || {};
    const alerts = {down:"Kapcsolat megszakadt",up:"Kapcsolat helyreállt",freeze:"Fagyveszély",
      start:"Öntözési szakasz indul",end:"Szakasz vége",delay:"Halasztás vagy kihagyás",
      adjust:"Időtartam módosult",fault:"Hiba vagy leállítás",test:"Próba és szimuláció"};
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
      `<div style="display:flex;align-items:end;gap:3px;height:80px">${days.map((d) => `<span title="${d} · ${reading(rain[d])} mm" style="flex:1;background:${rain[d] == null ? "#334355" : "#35d6eb"};border-radius:3px;height:${2 + (76 * (rain[d] || 0)) / max}px"></span>`).join("")}</div><p>${days[0].slice(5)} – ${days[29].slice(5)} · Az első napi előrejelzés, nem mért csapadék. Szürke = nincs adat.</p>`,
    );
    const sections = [
      () => `<div class="grid">${metric("Hőmérséklet", s.temp, "°C") + metric("Páratartalom", s.humidity, "%")}</div>
 <section class="hero"><small>${active.length ? "Aktív zóna" : "Következő időpont"}</small><h2>${active.length ? active.map(name).join(", ") : s.cfg.mode === "winter" ? "Téli szünet" : s.next ? time(s.next) : "Nincs ismert időpont"}</h2>
 <p>${s.pending && s.cfg.mode === "winter" ? "Ellenőrizd a szelepet!" : s.due ? (s.session ? `<progress id="elapsed" max="${s.session.minutes*60}"></progress>` : "") + '<span id="remaining">Tervezett váltás ' + time(s.due) + "</span>" : s.cfg.mode === "winter" ? "Az öntözés szünetel." : s.decision[1]}</p>${s.upcoming ? `<p>Soron következik · ${name(s.upcoming)}<br>Jelenlegi becslés · ${estimate(s.upcoming)}</p>` : ""}${buttons}</section>
 ${card("Zónák állapota", `<div class="dots">${z.map((x, j) => `<button title="${name(x.id)}" data-tab="1" class="${a[x.id]}">${s.numbers?.[x.id] ?? j + 1}</button>`).join("")}</div>`)}
 ${card("Mai előrejelzés", `<h3>${reading(s.forecast.precipitation)} mm · Hőmérsékleti szorzó ${esc(s.decision[0])}%</h3>${esc(s.decision[1])}`)}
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
          ${x.photo && /^\/local\/[a-z0-9_/-]+\.(jpg|jpeg|png|webp)$/i.test(x.photo) ? `<img class="garden" src="${esc(x.photo)}" alt="${title} · zónakép">` : ""}
          <div class="detail">${estimate(x.id)}<br>Következő tervezett kör · ${esc(nextZone(x.id))}</div>
          <div class="zform" ${open ? "" : "hidden"}>
          <label>Saját név<input data-k="${i}.label" type="text" maxlength="80" placeholder="${name(x.id)}" value="${esc(x.label || "")}"></label>
          <div class="grid">${num(i + ".minutes", "Alapidő (perc)", 1, 60, x.minutes)}${num(i + ".flow", "Vízhozam (l/perc)", 0, 500, x.flow)}</div>
          ${check(i + ".enabled", "Zóna engedélyezése", x.enabled)}${check(i + ".adjust", "Időjárás szerinti időtartam", x.adjust)}
          ${x.adjust ? num(i + ".rain_limit", "Saját esőhatár (mm) · 0 = közös", 0, 50, x.rain_limit ?? 0) : ""}
          <label>Zónakép · helyi elérési út<input type="text" data-k="${i}.photo" placeholder="/local/kert/terasz.jpg" value="${esc(x.photo)}"></label>
          ${!x.adjust ? `<label>Kézi korrekció <output>${x.percent}%</output><input type="range" min="-100" max="100" step="1" value="${x.percent}" data-k="${i}.percent"></label>` : ""}
          <div class="grid">${check(i+".morning","Reggel",x.morning)}${check(i+".evening","Este",x.evening)}</div>
          <div class="daypick">${["H","K","Sze","Cs","P","Szo","V"].map((v,j)=>check(i+".d"+j,v,x["d"+j])).join("")}</div>
          <label>Heti program szűrése<select data-k="${i}.rule">${Object.entries({all:"Kijelölt napok",odd:"Páratlan dátum",even:"Páros dátum",interval:"Ismétlődés"}).map(([v,n])=>`<option value="${v}" ${x.rule===v?"selected":""}>${n}</option>`).join("")}</select></label>
          ${x.rule==="interval" ? `<label>Kezdőnap<input type="date" required data-k="${i}.anchor" value="${esc(x.anchor)}"></label>${num(i+".interval","Hány naponta?",1,31,x.interval)}` : ""}
          ${num(i+".cycle","Szakasz hossza (perc) · 0 = folyamatos",0,60,x.cycle)}
          ${num(i+".soak","Beszivárgási szünet (perc)",1,60,x.soak)}
          <p>Mentett beállításokkal ma · ${estimate(x.id)}</p>
          ${s.cfg.mode === "live" ? `<button data-run="${i}" ${!x.enabled || s.busy ? "disabled" : ""}>Öntözés indítása</button>` : ""}</div>`
          }
          </section>`;
          })
          .join("")}</div>`;
      },
      () => {
        const weekdays = [
          "Hétfő",
          "Kedd",
          "Szerda",
          "Csütörtök",
          "Péntek",
          "Szombat",
          "Vasárnap",
        ];
        const slot = (row, i, am) => {
          const on = am ? "morning" : "evening",
            key = am ? "am" : "pm",
            label = weekdays[i] + (am ? " reggel" : " este");
          const toggle = (field, title) =>
            `<input type="checkbox" role="switch" aria-label="${title}" data-k="week.${i}.${field}" ${row[field] ? "checked" : ""}>`;
          return `<div class="slot">${toggle(on, label)}
          ${am && row.dawn ? '<span class="sunrise">Napkelte</span>' : `<input type="time" lang="hu-HU" required aria-label="${label} időpontja" data-k="week.${i}.${key}" value="${esc(row[key])}" ${row[on] ? "" : "disabled"}>`}
          ${am ? `<button data-dawn="${i}" aria-label="${weekdays[i]} napkeltekor" aria-pressed="${row.dawn}" title="Napkelte vagy megadott idő">${row.dawn ? "Fix idő" : "Napkelte"}</button>` : ""}</div>`;
        };
        return (
          card(
            "Heti öntözési program",
            `<div class="schedule">
          <div class="dayrow captions"><span>Nap</span><span>Reggel</span><span>Este</span></div>
          ${c.week.map((row, i) => `<div class="dayrow"><span class="weekday">${weekdays[i]}</span>${slot(row, i, true)}${slot(row, i, false)}</div>`).join("")}</div>
          <p>A zónák saját nap- és napszakbeállításai szűrik a heti programot. Ha még tart az előző öntözés, a következő kimarad.</p>`,
          ) +
          `<div class="grid timing">${card("Kézi halasztás",`<label>Újra engedélyezve ettől a naptól<input type="date" required data-k="hold" value="${esc(c.hold)}"></label><button data-a="today">Halasztás törlése</button><p>A kézi indítást is tiltja. Mentés után érvényes.</p>`)}${card("Zónaváltás", num("pause", "Szünet (mp)", 10, 600))}${card("Mentett program", `<h3>${s.cfg.mode === "winter" ? "Téli szünet" : s.next ? time(s.next) : "Nincs ismert időpont"}</h3><p>${modes[s.cfg.mode]}</p>`)}${card("Heti indítások", `<h3>${c.week.filter((x) => x.morning).length} reggeli · ${c.week.filter((x) => x.evening).length} esti</h3><p>Az időjárási szabályok mindkét indításra érvényesek.</p>`)}</div>` + agenda()
        );
      },
      () =>
        `<div class="grid">${metric("Mai minimum", s.forecast.templow, "°C") + metric("Mai maximum", s.forecast.temperature, "°C")}</div>` +
        card(
          "Várható csapadék ma",
          `<h2>${reading(s.forecast.precipitation)} mm</h2>${esc(s.decision[1])}`,
        ) +
        card(
          "Tiltási határok",
          num("rain", "Napi eső legalább (mm)", 1, 50) +
            num("frost", "Aktuális vagy minimum legfeljebb (°C)", 2, 12) +
            `<p>Korrekció a napi maximum alapján<br>20 °C alatt 50% · 20–24,9 °C 75% · 25–31,9 °C 100% · 32 °C-tól 120%. Legfeljebb 60 perc zónánként.</p><p>Minden zóna előtt újra ellenőrizzük az előrejelzést. Az időjáráshoz igazított idő a várható esővel arányosan csökken. A saját és a közös esőhatár közül az alacsonyabb érvényes.</p><p>Eső, zivatar, fagyveszély vagy hiányzó adat esetén a fix idejű zónák is kimaradnak.</p>`,
        ),
      () =>
        `<div>${stats()}</div>` +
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
          "Felület",
          `<button data-a="reload">Felület frissítése</button><p>A mentett beállítások azonnal érvényesek. Ha csak a felület változott, elég újratölteni az oldalt.</p>`,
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
          "Telefonos jelzések",
          Object.entries(alerts).map(([k,v])=>check("alert_"+k,v)).join("") +
          "<p>A kapcsolóknak a kiválasztott mobilalkalmazással van hatásuk.</p>"
        ) +
        card(
          "Vezérlő · v0.4.0",
          `<h3>${esc(info.model || "Rain Bird")} · ${Object.values(a).every(v=>["on","off"].includes(v))?"Elérhető":"Hiányos kapcsolat"}</h3>
          <p>Cím · ${esc(info.host)}<br>HA által jelzett verzió · ${esc(info.version)}<br>Legrégebbi zónajelentés · ${time(info.report)}</p>
          ${info.sync ? `<button data-a="sync" ${s.busy ? "disabled" : ""}>Óra szinkronizálása</button>` : "Időszinkronizálás nem érhető el. Ellenőrizd a Rain Bird eszköz gombjait."}`,
        ),
    ];
    const scroll = r.querySelector("main")?.scrollTop || 0;
    r.innerHTML = `<style>:host{display:block;height:100dvh;overflow:auto;background:transparent;color:#f1f5fb;font:15px/1.5 system-ui;--mint:#44ebbc;color-scheme:dark}*{box-sizing:border-box}main,nav,.tools{margin:auto;max-width:820px}main{padding:22px 16px 180px}header,.row,.dots,nav,.tools{display:flex;align-items:center;gap:10px}header{margin-bottom:24px}h1,h2,h3{margin:4px 0;line-height:1.2}h1{font-size:clamp(18px,4vw,27px)}h2{font-size:28px}b{margin-left:auto;background:#103831;color:var(--mint);padding:6px 10px;border-radius:20px;font-size:12px}small{display:block;text-transform:uppercase;letter-spacing:1.6px;color:#a6bad1;font:600 11px/1.5 system-ui;margin-bottom:9px}header small{color:var(--mint);margin:0}section{border:1px solid #263648;background:#141e30;padding:18px;border-radius:21px;min-width:0;overflow-wrap:anywhere}.hero{background:radial-gradient(circle at 95% -10%,#146660,transparent 60%),#102531;border-color:#235654}.content,.grid{display:grid;grid-template-columns:minmax(0,1fr);gap:13px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}strong{font-size:clamp(25px,6vw,41px);font-variant-numeric:tabular-nums}em,p{font-style:normal;color:#a7bbce;font-size:14px}em{color:#69d7ee;margin-right:6px}.dots{gap:6px;flex-wrap:wrap}.dots button{flex:1;padding:2px;min-width:28px;background:#23334a;color:#c3d6e5}.dots .on,button{background:var(--mint);color:#082522}.warn,.dots .unavailable,.dots .unknown{color:#ffb59e}button,input,select{min-height:42px;border:0;border-radius:12px;font:600 14px system-ui;cursor:pointer;padding:9px 13px;max-width:100%}button:disabled{opacity:.45;cursor:default}button+button{margin-left:3px}input,select{background:#101115;color:white;border:1px solid #334661;display:block;width:100%;margin-top:5px}input[type=checkbox]{display:inline-block;width:19px;min-height:19px;vertical-align:middle;margin:0 7px 0 0;accent-color:var(--mint)}label{display:block;margin:12px 0;color:#ccdeea;font-size:14px}article{padding:12px 0;border-top:1px solid #293445}footer{position:fixed;inset:auto 0 0;background:#101a29fa;border-top:1px solid #2b3b4e;padding-bottom:env(safe-area-inset-bottom)}nav{gap:0}nav button{background:none;color:#95aac1;padding:9px 0 14px;font-size:clamp(10px,2.55vw,13px);flex:1;margin:0;border-radius:0;border-top:2px solid transparent}svg{display:block;margin:0 auto 5px;width:23px}.chosen{color:var(--mint);border-color:currentColor}.tools{justify-content:space-between;padding:9px 15px}.stop{background:#41242e;color:#ffb4af}@media(min-width:700px){section{padding:23px}}@media(max-width:420px){section{padding:14px}small{letter-spacing:1px}.dots{gap:3px}.dots button{margin:0}main{padding-inline:11px}}:host{container-type:inline-size}
#wrap{height:100%;display:flex;flex-direction:column}
main{width:100%;flex:1;min-height:0;overflow-y:auto;padding-bottom:24px;max-width:1000px;scroll-padding-bottom:16px}
:host,main{scrollbar-width:none}
:host::-webkit-scrollbar,main::-webkit-scrollbar{display:none;width:0;height:0}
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
.muted .zn,.muted .zm{background:#292b30;color:#9daabd}
.zm{font-size:14px;font-weight:600;color:#c4d6eb;white-space:nowrap}
.zform{padding:0 18px 14px;border-top:1px solid #293849}
.zform label{margin:10px 0}
.zform .grid label{margin:0 0 6px}
.zform input[type=checkbox]{appearance:none;width:36px;height:21px;padding:3px;border:0;border-radius:18px;background:#45484f}
.zform input[type=checkbox]:before{display:block;content:"";background:white;border-radius:50%;width:15px;height:15px}
.zform input:checked{background:#11896e}
.zform input:checked:before{transform:translateX(15px)}
.order .zrow{padding:6px 12px;min-height:62px}
.arrows{gap:4px}.arrows button{font-size:20px;padding:4px;width:40px;margin:0}
@container(max-width:740px){.zoneList{grid-template-columns:minmax(0,1fr);gap:8px}.zrow{padding:12px;gap:9px;min-height:66px}.zt{font-size:15px}.zm{font-size:13px}.zn{width:35px;height:35px;font-size:14px}.zbar{gap:12px;flex-wrap:wrap}.zbar strong{font-size:16px}.zbar span{font-size:11px}.zbar button{font-size:12px;padding:7px}.order .zm{display:none}.zbar{margin-bottom:0}.zrow svg{width:15px}}
section,.hero,.zone{background:rgba(15,17,21,.81);border:1px solid rgba(255,255,255,.14);
 border-radius:clamp(20px,2.1cqw,36px);
 box-shadow:inset 0 1px 5px #ffffff12,inset 0 -2px 6px #ffffff06,0 3px 12px #0002}
.dayrow{display:grid;grid-template-columns:1fr 2.2fr 1.5fr;align-items:center;gap:12px;padding:9px 0;border-bottom:1px solid #ffffff21}
.weekday{font-weight:600}.captions{color:#b9c9de;font-size:13px}
.slot{display:flex;align-items:center;gap:10px;min-width:0}
.slot input[type=checkbox]{appearance:none;flex:none;width:38px;height:23px;border:0;margin:0;padding:3px;border-radius:20px;background:#45484f}
.slot input[type=checkbox]:before{display:block;content:"";background:white;border-radius:50%;width:17px;height:17px}
.slot input[type=checkbox]:checked{background:#11896e}
.slot input[type=checkbox]:checked:before{transform:translateX(15px)}
.slot input[type=time],.sunrise{width:120px;min-width:0;margin:0;min-height:39px;font-size:16px;padding:6px 9px}
.slot input:disabled,.slot:has(input:not(:checked)[type=checkbox]) .sunrise{opacity:.52}
.slot button{color:#c3d6e5;background:#293b52;min-height:36px;font-size:12px;padding:7px 10px}
.sunrise{color:#ffd58b;font-weight:600}
@container(max-width:680px){
.dayrow{grid-template-columns:1fr 1fr;gap:8px;align-items:start;padding:12px 0}
.weekday{grid-column:span 2}.captions span:first-child{display:none}
.captions{position:sticky;top:0;background:#191b20;z-index:1}
.slot{display:grid;grid-template-columns:36px minmax(0,1fr);gap:5px}
.slot input[type=time],.sunrise{width:100%;font-size:14px;padding:6px 2px}
.slot button{grid-column:2;padding:4px;min-height:30px}
.timing{grid-template-columns:1fr}
}
@container(min-width:1050px){
 main,.tools,nav{max-width: min(95%,1920px)}
 .content{gap:20px}
 .page0,.page3,.page5{grid-template-columns:repeat(2,minmax(0,1fr))}
 .page0 .hero{grid-column:2;grid-row:1/3}
 .page0 .hero, .page0>section:last-child{display:flex;flex-direction:column;justify-content:center;align-items:flex-start}
 .page0 .hero h2{font-size:36px}
 .page0 strong{font-size:48px}
 .page0>section:nth-child(4){grid-column:2;grid-row:3}
 .page0>section:last-child{grid-column:1/-1}
 .page2{grid-template-columns:minmax(0,2fr) minmax(280px,1fr);align-items:start}
 .timing{grid-template-columns:1fr;gap:16px}
 .timing>section:nth-child(2){grid-row:1}
 .dayrow{padding:12px 0}
 .page3>section:last-child{grid-column:1/-1}
 .page4{grid-template-columns:1fr 2fr;align-items:start}
 .page4>section{grid-column:2;grid-row:1/3}
 .page4>p{margin:0}
 .page4{grid-template-rows:auto 1fr}
 .page5{align-items:start}
 .zoneList{gap:18px}
 .zrow{padding:26px}
 .zt{font-size:19px}
}
@container(min-width:1650px){
 .zoneList:not(.order){grid-template-columns:repeat(4,minmax(0,1fr))}
 .zoneList:not(.order) .zrow{padding:24px 16px;gap:10px}
 .page0,.page2{column-gap:24px}
 .dayrow{padding:15px 0}
}
:host{position:relative;isolation:isolate;background:#101114}
:host::before{content:"";position:absolute;inset:0;pointer-events:none;z-index:-1;
 background:var(--rb-wall,var(--lovelace-background,var(--ha-panel-background,radial-gradient(ellipse at 92% 18%,#75401f 0%,transparent 42%),linear-gradient(155deg,#112228,#101117 54%,#211b1a))));
 background-position:var(--rb-position,center);background-size:cover;background-repeat:no-repeat;opacity:var(--rb-opacity,1)}
footer{background:linear-gradient(transparent,rgba(6,13,22,.58) 60%,rgba(6,13,22,.72));border:0}
nav button{border-color:#b0c9df55;color:#c9d6e5;text-shadow:0 1px 3px #000}
nav button.chosen{color:var(--mint);border-color:currentColor}
header{ text-shadow:0 1px 4px #000 }
section>small,.hero>small{font:500 clamp(16px,1.2cqw,22px)/1.35 system-ui;color:#f2f3f5;letter-spacing:normal;text-transform:none}
section p,.zs,.captions,.zbar span,.zhint{color:#d0d5db}
.dayrow,.row{border-color:#ffffff20}
.dots button:not(.on),.slot button,.zform input:not([type=checkbox]),input[type=number],input[type=time],select{background:#0b0e13ad;border:1px solid #ffffff26}
.dots button.off,.slot button{color:#eef2f6}
footer{padding:0 8px calc(10px + env(safe-area-inset-bottom));background:transparent}
nav,.tools{width:100%;max-width:820px}
nav{background:rgba(16,18,22,.9);box-shadow:inset 0 1px 5px #ffffff12,0 4px 14px #0003;border:1px solid #ffffff1c;border-radius:36px;padding:4px}
nav button,nav button.chosen{min-width:0;border:0;border-radius:30px;padding:7px 0;color:#e3e5e9;font-weight:500}
nav button.chosen{background:#ffead1;color:#19212a;text-shadow:none}
nav button.chosen svg{color:inherit}
.tools{padding:6px 4px}
.tools button{border-radius:26px}
@container(max-width:480px){nav button{font-size:clamp(9px,2.65cqw,12px)}nav{padding:3px}footer{padding-inline:4px}}
.garden{width:100%;height:145px;object-fit:cover;display:block}
.detail{padding:10px 18px 15px;font-size:13px;color:#b9d5db}
.daypick,.agenda{display:flex;flex-wrap:wrap;gap:10px}
.daypick label{display:flex;flex-direction:column;align-items:center;font-size:12px}
.agenda b,output{color:var(--mint)}.dim{opacity:.66}
progress,input[type=range]{accent-color:var(--mint);width:100%;display:block}
input[type=date]{background:#141c25;padding:8px;color:white;border:1px solid #536375;border-radius:10px}
section,.content>div{min-width:0;overflow-wrap:anywhere}
.page2>section:last-child{grid-column:1/-1}

/* Casa Glass */
:host {
  --cg-surface: radial-gradient(ellipse at 23% -18%, #ffffff44, transparent 58%),
    linear-gradient(148deg, #303035ed, #141418ed 76%);
  --cg-gold: radial-gradient(ellipse at 25% -15%, #fff3cc66, transparent 58%),
    linear-gradient(145deg, #965f1d, #412506);
  --cg-rim: inset 0 2px 3px #ffffff65, inset 0 -4px 10px #0005,
    inset 0 0 0 3px #ffffff08, 0 5px 14px #0003;
}
button:focus-visible, input:focus-visible, select:focus-visible, summary:focus-visible {
  outline: 2px solid #ffdb97; outline-offset: -3px;
}
section, .hero, .zone, nav {
  background: var(--cg-surface); border: 1px solid #fff0d64d;
  border-radius: 26px; box-shadow: var(--cg-rim); color: #fffaf4;
}
nav button.chosen {
  background: var(--cg-gold); border-color: #ffda8b; color: #fff9eb;
  box-shadow: var(--cg-rim), inset 0 0 18px #ffce742e;
}

nav { border-radius: 36px; }
.zone.watering, .dots button.on {
  background: radial-gradient(ellipse at 20% -15%,#dcfff252,transparent 58%),
    linear-gradient(135deg,#14604c,#0a352c);
  border-color:#64ebbd; color:#edfff8; box-shadow:var(--cg-rim);
}
.watering .zn { background:#09342a; color:#87ffda; }
.zone.missing { border:1px dashed #f69a82; }
.zone.opened { border-color:#8fefd8; }
.dots button { border-radius:15px; border:1px solid #ffffff36; background:#14151b91; }
@container (max-width:740px) { section,.hero,.zone { border-radius:19px; } }
</style><div id="wrap"><main><header><img width="38" height="38" alt="" src="/casa-irrigation-assets/icon.png?v=0.4.0"><div><small>${this.h.demo ? "DEMÓ" : "v0.4.0"}</small><h1>${t ? tabs[t] : "Rain Bird zónavezérlés"}</h1></div><b>${modes[s.cfg.mode]}</b></header>
 ${Object.values(a).some((v) => !["on", "off"].includes(v)) ? '<p class="warn">Van elérhetetlen zóna. Indítás tiltva.</p>' : ""}
 <div class="content page${t}">${sections[t]()}</div></main>
 <footer><div class="tools"><button data-a="stop" class="stop">■ Leállítás és zár</button><button data-a="save" ${this.dirty ? "" : "disabled"}>Mentés</button></div><nav>${tabs.map((x, i) => `<button data-tab="${i}" class="${i === t ? "chosen" : ""}">${icon(i)}${x}</button>`).join("")}</nav></footer></div>`;
    r.querySelector("main").scrollTop = scroll;
    this.clock();
    r.querySelector("#wrap").oninput = (e) => {
      const el = e.target,
        k = el.dataset.k;
      if (!k) return;
      if (el.type === "range") el.parentElement.querySelector("output").textContent = el.value+"%";
      const v =
        el.type === "checkbox"
          ? el.checked
          : ["number","range"].includes(el.type)
            ? el.valueAsNumber
            : el.value;
      if (k.startsWith("week.")) {
        const [, i, field] = k.split(".");
        c.week[i][field] = v;
        if (el.type === "checkbox") {
          this.dirty = true;
          this.render();
          return;
        }
      } else if (k.includes(".")) {
        let [i, key] = k.split(".");
        z[i][key] = v;
        if (key === "rule" && v === "interval" && z[i].anchor === "2000-01-01") z[i].anchor = s.now.slice(0,10);
        if (key === "enabled" || key === "adjust" || key === "rule") {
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
      const { tab, dawn, a, run } = el.dataset;
      if (a === "today") {
        c.hold = s.now.slice(0,10);
        this.dirty = true;
        return this.render();
      }
      if (a === "sync" && info.sync && !s.busy && confirm("Beállítod a vezérlő óráját a Home Assistant idejére?")) {
        this.h.callService("button","press",{entity_id:info.sync}).catch(e=>alert(e.message));
        return;
      }
      if (a === "reload") {
        if (
          !this.dirty ||
          confirm("A nem mentett módosítások elvesznek. Újratöltöd az oldalt?")
        )
          location.reload();
        return;
      }
      if (a === "stop") return this.send("stop");
      if (tab != null) {
        this.tab = Number(tab);
        this.render();
        r.querySelector("main").scrollTop = 0;
        return;
      }
      if (dawn != null) {
        c.week[dawn].dawn = !c.week[dawn].dawn;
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
        for (const [i, row] of c.week.entries()) {
          if (
            !row.am ||
            !row.pm ||
            (row.morning && row.evening && !row.dawn && row.pm <= row.am)
          ) {
            this.tab = 2;
            this.render();
            const rday = r.querySelectorAll(".dayrow")[i + 1];
            rday.scrollIntoView({ block: "center" });
            return alert(
              rday.querySelector(".weekday").textContent +
                " – Adj meg érvényes időpontokat. Az esti indítás legyen később a reggelinél.",
            );
          }
        }
        const bad = z.find(
          (x) =>
            !Number.isInteger(x.cycle) || x.cycle<0 || x.cycle>60 ||
            !Number.isInteger(x.soak) || x.soak<1 || x.soak>60 ||
            !Number.isInteger(x.minutes) ||
            x.minutes < 1 ||
            x.minutes > 60 ||
            !Number.isInteger(x.flow) ||
            x.flow < 0 ||
            x.flow > 500 ||
            !Number.isInteger(x.rain_limit) ||
            x.rain_limit < 0 ||
            x.rain_limit > 50,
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
