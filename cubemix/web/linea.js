// Línea de tiempo del editor: onda de la canción de GD, partes, acordes, frases
// de la letra que se arrastran compás a compás, y reproducción al momento con
// Web Audio (la voz ya viene estirada al BPM del nivel, así que solo hay que
// programar cada trozo en su sitio).
"use strict";

const NOMBRES_NOTA = "C C# D D# E F F# G G# A A# B".split(" ");
const TRIADAS = {};
NOMBRES_NOTA.forEach((n, i) => {
  TRIADAS[n] = [i, (i + 4) % 12, (i + 7) % 12];
  TRIADAS[n + "m"] = [i, (i + 3) % 12, (i + 7) % 12];
});
const ZONA_DB = { s: 0, m: -1, d: -2 };
const COLOR_PARTE = { drop: "#ff4fd8", media: "#8b5cff", suave: "#3ef2ff", intro: "#7dff5a", final: "#ffd23f" };

function escalaDe(tonica, modo) {
  const iv = modo === "mayor" ? [0, 2, 4, 5, 7, 9, 11] : [0, 2, 3, 5, 7, 8, 10];
  return new Set(iv.map(x => (tonica + x) % 12));
}

function puntuarNota(pc, acorde, esc) {
  const a = TRIADAS[acorde];
  if (!a) return 0;
  if (a.includes(pc)) return 1;
  if (a.some(x => [1, 11].includes(((pc - x) % 12 + 12) % 12))) return -0.8;
  return esc.has(pc) ? 0.4 : -1;
}

function tiempoBonito(s) {
  if (!isFinite(s)) return "–";
  const neg = s < 0; s = Math.abs(s);
  const m = Math.floor(s / 60), r = s - m * 60;
  return (neg ? "-" : "") + m + ":" + r.toFixed(1).padStart(4, "0");
}

class Linea {
  constructor(app) {
    this.app = app;
    this.scroll = document.getElementById("linea-scroll");
    this.lienzo = document.getElementById("lienzo");
    this.canvas = document.createElement("canvas");
    this.lienzo.appendChild(this.canvas);
    this.capaClips = document.createElement("div");
    this.capaClips.className = "carril-voz";
    this.lienzo.appendChild(this.capaClips);
    this.cabezal = document.createElement("div");
    this.cabezal.className = "cabezal";
    this.lienzo.appendChild(this.cabezal);
    this.fantasma = document.createElement("div");
    this.fantasma.className = "fantasma oculto";
    this.lienzo.appendChild(this.fantasma);
    this.pxs = 36;           // píxeles por segundo
    this.sel = null;
    this.pos = 0;
    this.sonando = false;
    this.ctx = null;
    this.buffers = {};
    this.fuentes = [];
    this.Y = { regla: 0, partes: 34, acordes: 62, onda: 86, voz: 214, alto: 300 };
    this.scroll.addEventListener("scroll", () => this.dibujar());
    addEventListener("resize", () => this.dibujar());
    this.canvas.addEventListener("pointerdown", e => this.clicFondo(e));
    this.lienzo.addEventListener("dragover", e => this.sobre(e));
    this.lienzo.addEventListener("dragleave", () => this.fantasma.classList.add("oculto"));
    this.lienzo.addEventListener("drop", e => this.soltar(e));
    new ResizeObserver(() => this.dibujar()).observe(this.scroll);
  }

  // ------------------------------------------------------------------ datos
  async cargar(pid, A, C) {
    this.pid = pid; this.A = A; this.C = C;
    const g = A.gd.rejilla, v = A.voz.rejilla;
    this.gd = { origen: g.origen, compas: g.compas, pulso: g.pulso };
    this.voz = { origen: v.origen, compas: v.compas };
    this.f = A.mapa.f; this.vel = A.mapa.velocidad; this.adel = A.adelanto;
    this.dur = A.gd.duracion;
    this.parar();
    this.pos = A.tramo[0];
    const ini = Math.max(0, A.tramo[0] - 4);
    this.lienzo.style.width = (this.dur * this.pxs) + "px";
    await this.cargarAudio();
    this.pintarClips();
    this.biblioteca();
    this.detalle();
    requestAnimationFrame(() => { this.scroll.scrollLeft = ini * this.pxs; this.dibujar(); });
  }

  url(nombre) { return `/p/${encodeURIComponent(this.pid)}/vista/${nombre}`; }

  async buffer(nombre) {
    if (this.buffers[nombre]) return this.buffers[nombre];
    this.asegurarCtx();
    const r = await fetch(this.url(nombre));
    if (!r.ok) throw new Error("No encuentro " + nombre);
    const b = await this.ctx.decodeAudioData(await r.arrayBuffer());
    this.buffers[nombre] = b;
    return b;
  }

  asegurarCtx() {
    if (this.ctx) return;
    this.ctx = new AudioContext({ sampleRate: 44100 });
    this.maestro = this.ctx.createGain();
    this.maestro.gain.value = new URLSearchParams(location.search).has("silencio") ? 0 : 1;
    this.maestro.connect(this.ctx.destination);
  }

  nombreGD() { const s = this.C.transporte | 0; return `gd_t${s >= 0 ? "+" : ""}${s}.wav`; }

  async cargarAudio() {
    this.bufGD = await this.buffer(this.nombreGD());
    this.bufVoz = await this.buffer("voz.wav");
    this.picos = this.calcularPicos(this.bufGD);
  }

  calcularPicos(b) {
    const d0 = b.getChannelData(0), d1 = b.numberOfChannels > 1 ? b.getChannelData(1) : d0;
    const paso = Math.round(b.sampleRate / 200), n = Math.floor(d0.length / paso);
    const mx = new Float32Array(n), rms = new Float32Array(n);
    let tope = 1e-6;
    for (let i = 0; i < n; i++) {
      let m = 0, q = 0, k = 0;
      for (let j = i * paso, e = j + paso; j < e; j += 3) { const v = Math.abs(d0[j] + d1[j]) * .5; if (v > m) m = v; q += v * v; k++; }
      mx[i] = m; rms[i] = Math.sqrt(q / k); if (rms[i] > tope) tope = rms[i];
    }
    for (let i = 0; i < n; i++) rms[i] /= tope;
    return { mx, rms, porSeg: 200 };
  }

  // ------------------------------------------------------------------ mapa voz -> nivel
  compasDestino(t, k) { return this.f * ((t - this.voz.origen) / this.voz.compas) + k; }
  destino(t, k) { return this.gd.origen + this.gd.compas * this.compasDestino(t, k); }
  compasGD(t) { return (t - this.gd.origen) / this.gd.compas; }
  tiempoCompas(c) { return this.gd.origen + c * this.gd.compas; }
  x(t) { return t * this.pxs; }

  puntuar(clip) {
    const N = this.A.notas, s = this.C.transporte | 0;
    let suma = 0, peso = 0;
    for (const [t, z, r] of N) {
      if (t < clip.a || t >= clip.b) continue;
      const info = this.A.gd.acordes[Math.floor(this.compasDestino(t, clip.k))];
      if (!info) continue;
      const pc = ((Math.round(z - s) % 12) + 12) % 12;
      suma += r * puntuarNota(pc, info.acorde, escalaDe(info.tonica, info.modo));
      peso += r;
    }
    return peso > 0.17 ? suma / peso : null;
  }

  parteEn(c) { return this.A.gd.partes.find(p => c >= p.ini && c < p.fin); }

  // ------------------------------------------------------------------ dibujo
  dibujar() {
    if (!this.A) return;
    const dpr = devicePixelRatio, W = this.scroll.clientWidth, H = Math.max(this.Y.alto, this.scroll.clientHeight - 4);
    const x0 = this.scroll.scrollLeft;
    this.canvas.width = W * dpr; this.canvas.height = H * dpr;
    this.canvas.style.width = W + "px"; this.canvas.style.height = H + "px";
    this.canvas.style.left = x0 + "px";
    this.lienzo.style.height = H + "px";
    this.Y.voz = Math.max(214, H - 104);
    this.capaClips.style.top = (this.Y.voz + 10) + "px";
    const cx = this.canvas.getContext("2d");
    cx.setTransform(dpr, 0, 0, dpr, -x0 * dpr, 0);
    const t0 = x0 / this.pxs, t1 = (x0 + W) / this.pxs;
    const Y = this.Y, [ti, tf] = this.A.tramo;

    // fondo de carriles
    cx.fillStyle = "rgba(8,4,24,.55)"; cx.fillRect(x0, Y.onda, W, Y.voz - Y.onda - 6);
    const gv = cx.createLinearGradient(0, Y.voz, 0, H);
    gv.addColorStop(0, "rgba(255,79,216,.10)"); gv.addColorStop(1, "rgba(62,242,255,.06)");
    cx.fillStyle = gv; cx.fillRect(x0, Y.voz, W, H - Y.voz);

    // compases
    const pxCompas = this.gd.compas * this.pxs;
    const c0 = Math.floor(this.compasGD(t0)) - 1, c1 = Math.ceil(this.compasGD(t1)) + 1;
    const cada = pxCompas < 14 ? 8 : pxCompas < 28 ? 4 : 1;
    cx.font = "13px Lilita, sans-serif"; cx.textBaseline = "middle";
    for (let c = c0; c <= c1; c++) {
      const x = this.x(this.tiempoCompas(c));
      const fuerte = c % 4 === 0;
      cx.strokeStyle = fuerte ? "rgba(139,92,255,.55)" : "rgba(139,92,255,.18)";
      cx.lineWidth = fuerte ? 1.5 : 1;
      cx.beginPath(); cx.moveTo(x, Y.partes); cx.lineTo(x, H); cx.stroke();
      if (c % cada === 0) { cx.fillStyle = fuerte ? "#ffd23f" : "#b9aee8"; cx.fillText(String(c), x + 4, 11); }
      if (pxCompas > 30) {      // pulsos
        cx.strokeStyle = "rgba(255,255,255,.06)";
        for (let p = 1; p < 4; p++) { const xp = x + p * pxCompas / 4; cx.beginPath(); cx.moveTo(xp, Y.onda); cx.lineTo(xp, Y.voz - 6); cx.stroke(); }
      }
      const ac = this.A.gd.acordes[c];
      if (ac && pxCompas > 34) {
        const tr = this.C.transporte | 0, i = NOMBRES_NOTA.indexOf(ac.acorde.replace("m", ""));
        const nom = NOMBRES_NOTA[((i + tr) % 12 + 12) % 12] + (ac.acorde.endsWith("m") ? "m" : "");
        cx.fillStyle = "rgba(255,255,255,.75)"; cx.font = "12px Segoe UI, sans-serif"; cx.fillText(nom, x + 4, Y.acordes + 11);
        cx.font = "13px Lilita, sans-serif";
      }
    }
    // tiempos
    cx.fillStyle = "#7f74b8"; cx.font = "11px Segoe UI, sans-serif";
    const pasoT = this.pxs > 60 ? 2 : this.pxs > 25 ? 5 : 10;
    for (let t = Math.floor(t0 / pasoT) * pasoT; t < t1; t += pasoT) cx.fillText(tiempoBonito(t).replace(/\.\d$/, ""), this.x(t) + 3, 25);

    // partes
    for (const p of this.A.gd.partes) {
      const a = this.x(this.tiempoCompas(p.ini)), b = this.x(this.tiempoCompas(p.fin));
      if (b < x0 || a > x0 + W) continue;
      const col = COLOR_PARTE[p.tipo] || "#8b5cff";
      cx.fillStyle = col + "33"; cx.fillRect(a, Y.partes, b - a, 24);
      cx.fillStyle = col + "14"; cx.fillRect(a, Y.onda, b - a, Y.voz - Y.onda - 6);
      cx.strokeStyle = col; cx.lineWidth = 2; cx.strokeRect(a + 1, Y.partes + 1, b - a - 2, 22);
      cx.save(); cx.shadowColor = col; cx.shadowBlur = 10; cx.fillStyle = "#fff"; cx.font = "14px Lilita, sans-serif";
      cx.fillText(t("parte_" + p.tipo), Math.max(a, x0) + 8, Y.partes + 13); cx.restore();
    }

    // onda
    if (this.picos) {
      const { mx, rms, porSeg } = this.picos, mid = (Y.onda + Y.voz - 6) / 2, alto = (Y.voz - 6 - Y.onda) / 2 - 4;
      const grad = cx.createLinearGradient(0, mid - alto, 0, mid + alto);
      grad.addColorStop(0, "#ff4fd8"); grad.addColorStop(.5, "#3ef2ff"); grad.addColorStop(1, "#8b5cff");
      for (let px = Math.floor(x0); px < x0 + W; px++) {
        const ta = px / this.pxs, tb = (px + 1) / this.pxs;
        let m = 0, r = 0;
        for (let i = Math.floor(ta * porSeg), e = Math.min(mx.length, Math.ceil(tb * porSeg)); i < e; i++) { if (mx[i] > m) m = mx[i]; if (rms[i] > r) r = rms[i]; }
        const dentro = ta >= ti && ta <= tf;
        const h = Math.max(1, Math.min(1, m) * alto * 0.92), hr = Math.max(1, Math.pow(r, 1.6) * alto * 0.92);
        cx.fillStyle = dentro ? "rgba(139,92,255,.35)" : "rgba(185,174,232,.12)";
        cx.fillRect(px, mid - h, 1, 2 * h);
        cx.fillStyle = dentro ? grad : "rgba(185,174,232,.28)";
        cx.fillRect(px, mid - hr, 1, 2 * hr);
      }
    }
    // fuera del tramo
    cx.fillStyle = "rgba(5,2,16,.55)";
    if (ti > t0) cx.fillRect(x0, Y.partes, this.x(ti) - x0, H);
    if (tf < t1) cx.fillRect(this.x(tf), Y.partes, x0 + W - this.x(tf), H);
    for (const t of [ti, tf]) {
      cx.strokeStyle = "#ffd23f"; cx.lineWidth = 3; cx.setLineDash([8, 6]);
      cx.beginPath(); cx.moveTo(this.x(t), Y.partes); cx.lineTo(this.x(t), H); cx.stroke(); cx.setLineDash([]);
    }
    cx.fillStyle = "#ffd23f"; cx.font = "13px Lilita, sans-serif";
    cx.fillText("VOZ", x0 + 10, Y.voz + 4);
    this.moverCabezal();
  }

  moverCabezal() { this.cabezal.style.left = this.x(this.pos) + "px"; }

  // ------------------------------------------------------------------ clips
  pintarClips() {
    this.capaClips.innerHTML = "";
    this.C.clips.forEach((c, i) => {
      c.id = i;
      const el = document.createElement("div");
      el.className = "clip";
      el.dataset.i = i;
      el.innerHTML = `<span class="tx"></span><span class="zona"></span><span class="eco-ico"></span>`;
      el.querySelector(".tx").textContent = c.texto;
      el.addEventListener("pointerdown", e => this.agarrar(e, c, el));
      this.capaClips.appendChild(el);
      this.colocarClip(c, el);
    });
  }

  colocarClip(c, el) {
    el = el || this.capaClips.querySelector(`[data-i="${c.id}"]`);
    if (!el) return;
    const a = this.destino(c.a, c.k), b = this.destino(c.b, c.k);
    el.style.left = this.x(a) + "px";
    el.style.width = Math.max(24, this.x(b) - this.x(a)) + "px";
    const p = this.puntuar(c);
    c.puntos = p == null ? null : Math.round(p * 100) / 100;
    el.classList.remove("bien", "medio", "mal");
    el.classList.add(p == null ? "medio" : p > 0.35 ? "bien" : p > 0.05 ? "medio" : "mal");
    el.classList.toggle("sel", this.sel === c);
    el.querySelector(".zona").textContent = t("zona_" + (c.zona || "m"));
    el.querySelector(".eco-ico").textContent = c.eco > 0 ? "🔊" : "";
    el.title = `${c.texto}\n${t("compas")} ${this.compasDestino(c.a, c.k).toFixed(2)}`;
  }

  agarrar(e, c, el) {
    if (e.button !== 0) return;
    e.preventDefault();
    this.seleccionar(c);
    const x0 = e.clientX, k0 = c.k;
    let movido = false;
    el.setPointerCapture(e.pointerId);
    el.classList.add("arrastrando");
    const mover = ev => {
      const dk = Math.round((ev.clientX - x0) / this.pxs / this.gd.compas);
      if (dk !== c.k - k0) { c.k = k0 + dk; movido = true; this.colocarClip(c, el); this.detalle(); }
    };
    const soltar = () => {
      el.classList.remove("arrastrando");
      el.removeEventListener("pointermove", mover);
      el.removeEventListener("pointerup", soltar);
      if (movido) {
        const p = this.parteEn(Math.floor(this.compasDestino(c.a, c.k)));
        if (p) c.zona = { drop: "d", media: "m", suave: "s", intro: "s", final: "d" }[p.tipo] || c.zona;
        this.colocarClip(c, el); this.cambiado();
        if (this.sonando) this.reproducir(this.posicion());
      }
    };
    el.addEventListener("pointermove", mover);
    el.addEventListener("pointerup", soltar);
  }

  seleccionar(c) {
    this.sel = c;
    this.capaClips.querySelectorAll(".clip").forEach(el => el.classList.toggle("sel", +el.dataset.i === (c ? c.id : -1)));
    this.detalle();
  }

  cambiado() {
    this.C.editada = true;
    this.biblioteca();
    this.app.guardarColocacion(this.C);
  }

  detalle() {
    const caja = document.getElementById("detalle-cuerpo");
    const c = this.sel;
    if (!c || !this.C.clips.includes(c)) { caja.className = "sub"; caja.innerHTML = t("frase_nada"); return; }
    const p = this.puntuar(c);
    const estrellas = p == null ? "–" : "★".repeat(Math.max(1, Math.min(5, Math.round((p + 1) * 2.5)))).padEnd(5, "☆");
    caja.className = "";
    caja.innerHTML = `
      <div class="texto-clip"></div>
      <div class="fila"><label>${t("desde")}</label><span class="chip">${tiempoBonito(c.a)} → ${tiempoBonito(c.b)}</span></div>
      <div class="fila sin-salto"><label>${t("compas")}</label><button class="boton peque gris" data-k="-1">◀</button>
        <span class="chip cian">${Math.round(this.compasDestino(c.a, c.k) + .499)}</span><button class="boton peque gris" data-k="1">▶</button></div>
      <div class="fila"><label>${t("acordes")}</label><span class="estrellas">${estrellas}</span><span class="chip">${p == null ? "–" : p.toFixed(2)}</span></div>
      <div class="fila"><label>${t("zona")}</label><select class="entrada" id="d-zona" style="flex:1">
        ${["s", "m", "d"].map(z => `<option value="${z}" ${c.zona === z ? "selected" : ""}>${t("zona_" + z)}</option>`).join("")}</select></div>
      <div class="fila"><label>${t("volumen")}</label><input type="range" id="d-db" min="-6" max="6" step="0.5" value="${c.db || 0}"><span class="chip" id="d-db-v">${(+c.db || 0).toFixed(1)} dB</span></div>
      <div class="fila"><label>${t("eco")}</label><input type="range" id="d-eco" min="0" max="0.7" step="0.05" value="${c.eco || 0}"></div>
      <div class="fila"><button class="boton peque cian" id="d-oir">${t("escuchar")}</button><button class="boton peque gris" id="d-dividir">${t("dividir")}</button><button class="boton peque rojo" id="d-quitar">${t("quitar")}</button></div>`;
    caja.querySelector(".texto-clip").textContent = "“" + c.texto + "”";
    this.marcarFuerte(caja.querySelector(".texto-clip"), c);
    caja.querySelectorAll("[data-k]").forEach(b => b.onclick = () => { c.k += +b.dataset.k; this.colocarClip(c); this.detalle(); this.cambiado(); });
    caja.querySelector("#d-zona").onchange = e => { c.zona = e.target.value; this.colocarClip(c); this.cambiado(); };
    caja.querySelector("#d-db").oninput = e => { c.db = +e.target.value; caja.querySelector("#d-db-v").textContent = c.db.toFixed(1) + " dB"; };
    caja.querySelector("#d-db").onchange = () => this.cambiado();
    caja.querySelector("#d-eco").onchange = e => { c.eco = +e.target.value; this.colocarClip(c); this.cambiado(); };
    caja.querySelector("#d-oir").onclick = () => this.reproducir(Math.max(0, this.destino(c.a, c.k) - 2));
    caja.querySelector("#d-dividir").onclick = () => this.dividir(c);
    caja.querySelector("#d-quitar").onclick = () => this.quitar(c);
  }

  dividir(c) {
    const fr = this.A.voz.frases.filter(f => f.a >= c.a - 0.05 && f.b <= c.b + 0.05);
    if (fr.length < 2) return;
    const nuevos = fr.map(f => ({ ...c, a: f.a, b: f.b, texto: f.texto, eco: 0 }));
    nuevos[nuevos.length - 1].eco = c.eco || 0;
    this.C.clips.splice(this.C.clips.indexOf(c), 1, ...nuevos);
    this.sel = nuevos[0];
    this.pintarClips(); this.detalle(); this.cambiado();
  }

  quitar(c) {
    this.C.clips.splice(this.C.clips.indexOf(c), 1);
    this.sel = null;
    this.pintarClips(); this.detalle(); this.cambiado();
  }

  /** Letra que Song File Hub podría no aceptar (solo Geometry Dash): un 🔞 con el motivo. */
  marcarFuerte(el, { a, b }) {
    const f = (this.fuerte || []).filter(x => x.a < b - .02 && x.b > a + .02);
    if (!f.length) return;
    const m = document.createElement("span");
    m.className = "fuerte";
    m.textContent = "🔞";
    m.title = t("norma_letra") + "\n" + f.map(x => `${t("fuerte_" + x.tipo)}: “${x.texto}”`).join("\n");
    el.appendChild(m);
  }

  // ------------------------------------------------------------------ biblioteca (arrastrar al carril)
  biblioteca() {
    const caja = document.getElementById("biblioteca");
    caja.innerHTML = "";
    for (const s of this.A.voz.secciones) {
      const usado = this.C.clips.some(c => c.a < s.b && c.b > s.a);
      const el = document.createElement("div");
      el.className = "trozo" + (usado ? " usado" : "");
      el.draggable = true;
      el.innerHTML = `<span class="tipo ${s.tipo}">${t(s.tipo)}</span><span class="tx"></span>`;
      el.querySelector(".tx").textContent = s.texto.length > 90 ? s.texto.slice(0, 88) + "…" : s.texto;
      el.title = `${tiempoBonito(s.a)} → ${tiempoBonito(s.b)}`;
      this.marcarFuerte(el, s);
      el.addEventListener("dragstart", e => { this.arrastrandoSec = s; e.dataTransfer.setData("text/plain", "cubemix"); e.dataTransfer.effectAllowed = "copy"; });
      el.addEventListener("dblclick", () => this.reproducirSeccion(s));
      caja.appendChild(el);
    }
  }

  compasBajoRaton(e) {
    const r = this.lienzo.getBoundingClientRect();
    return Math.round(this.compasGD((e.clientX - r.left) / this.pxs));
  }

  sobre(e) {
    const s = this.arrastrandoSec;
    if (!s) return;
    e.preventDefault();
    const c = this.compasBajoRaton(e), k = c - this.f * s.golpe;
    const a = this.destino(s.a, k), b = this.destino(s.b, k);
    Object.assign(this.fantasma.style, { left: this.x(a) + "px", width: (this.x(b) - this.x(a)) + "px", top: (this.Y.voz + 10) + "px" });
    this.fantasma.classList.remove("oculto");
  }

  soltar(e) {
    const s = this.arrastrandoSec;
    this.fantasma.classList.add("oculto");
    if (!s) return;
    e.preventDefault();
    this.arrastrandoSec = null;
    const c = this.compasBajoRaton(e), k = Math.round(c - this.f * s.golpe);
    const p = this.parteEn(c);
    const clip = { a: s.a, b: s.b, k, zona: p ? ({ drop: "d", media: "m", suave: "s", intro: "s" }[p.tipo] || "m") : "m",
                   db: 0, eco: 0, texto: s.texto, seccion: s.id };
    this.C.clips.push(clip);
    this.C.clips.sort((x, y) => this.destino(x.a, x.k) - this.destino(y.a, y.k));
    this.pintarClips();
    this.seleccionar(clip);
    this.cambiado();
  }

  // ------------------------------------------------------------------ zoom y clic
  zoom(factor) {
    const centro = (this.scroll.scrollLeft + this.scroll.clientWidth / 2) / this.pxs;
    this.pxs = Math.max(4, Math.min(260, this.pxs * factor));
    this.lienzo.style.width = (this.dur * this.pxs) + "px";
    this.C.clips.forEach(c => this.colocarClip(c));
    this.scroll.scrollLeft = centro * this.pxs - this.scroll.clientWidth / 2;
    this.dibujar();
  }

  clicFondo(e) {
    const r = this.lienzo.getBoundingClientRect();
    const t0 = Math.max(0, Math.min(this.dur, (e.clientX - r.left) / this.pxs));
    this.seleccionar(null);
    if (this.sonando) this.reproducir(t0); else { this.pos = t0; this.moverCabezal(); this.app.reloj(t0); }
  }

  // ------------------------------------------------------------------ sonido
  async reproducir(desde) {
    this.asegurarCtx();
    if (this.ctx.state === "suspended") await this.ctx.resume();
    this.pararFuentes();
    desde = Math.max(0, Math.min(this.dur - 0.1, desde ?? this.pos));
    const t0 = this.ctx.currentTime + 0.06;
    const m = this.ctx.createBufferSource();
    m.buffer = this.bufGD;
    const gm = this.ctx.createGain(); gm.gain.value = 0.82;
    m.connect(gm).connect(this.maestro);
    m.start(t0, desde);
    this.fuentes.push(m);
    for (const c of this.C.clips) {
      const pre = 0.02;
      let ini = this.destino(c.a - pre, c.k) + this.adel;
      let off = (c.a - pre) / this.vel;
      let dur = (c.b - c.a + pre + 0.05) / this.vel;
      if (ini + dur < desde) continue;
      if (ini < desde) { off += desde - ini; dur -= desde - ini; ini = desde; }
      const s = this.ctx.createBufferSource();
      s.buffer = this.bufVoz;
      const g = this.ctx.createGain();
      const nivel = Math.pow(10, ((+c.db || 0) + (ZONA_DB[c.zona] ?? -1)) / 20) * 1.15;
      const cuando = t0 + (ini - desde);
      g.gain.setValueAtTime(0, cuando);
      g.gain.linearRampToValueAtTime(nivel, cuando + 0.012);
      g.gain.setValueAtTime(nivel, cuando + Math.max(0.013, dur - 0.04));
      g.gain.linearRampToValueAtTime(0, cuando + dur);
      s.connect(g).connect(this.maestro);
      s.start(cuando, off, dur);
      this.fuentes.push(s);
    }
    this.t0 = t0; this.desde = desde; this.sonando = true;
    this.ultimoPulso = Math.floor((desde - this.gd.origen) / this.gd.pulso);
    this.app.botonPlay(true);
    const anim = () => {
      if (!this.sonando) return;
      this.pos = this.posicion();
      this.moverCabezal();
      this.app.reloj(this.pos);
      const p = Math.floor((this.pos - this.gd.origen) / this.gd.pulso);
      if (p !== this.ultimoPulso) { this.ultimoPulso = p; Fondo.golpe(); }
      const x = this.x(this.pos), sl = this.scroll.scrollLeft, w = this.scroll.clientWidth;
      if (x > sl + w * 0.85 || x < sl) this.scroll.scrollLeft = x - w * 0.25;
      if (this.pos >= this.dur) { this.parar(); return; }
      requestAnimationFrame(anim);
    };
    requestAnimationFrame(anim);
  }

  reproducirSeccion(s) {
    // escuchar un trozo de la biblioteca tal cual (voz sola, estirada)
    this.asegurarCtx();
    this.parar();
    const src = this.ctx.createBufferSource();
    src.buffer = this.bufVoz;
    src.connect(this.maestro);
    src.start(this.ctx.currentTime + 0.02, s.a / this.vel, (s.b - s.a) / this.vel + 0.1);
    this.fuentes.push(src);
  }

  posicion() { return this.desde + (this.ctx.currentTime - this.t0); }

  pararFuentes() {
    for (const f of this.fuentes) { try { f.stop(); } catch (_) { /* ya parada */ } }
    this.fuentes = [];
  }

  parar() {
    if (this.sonando) this.pos = this.posicion();
    this.pararFuentes();
    this.sonando = false;
    this.app && this.app.botonPlay(false);
  }

  alternar() { if (this.sonando) this.parar(); else this.reproducir(this.pos); }

  async cambiarTono(s) {
    const estaba = this.sonando, desde = this.sonando ? this.posicion() : this.pos;
    this.parar();
    this.C.transporte = s;
    this.bufGD = await this.buffer(this.nombreGD());
    this.picos = this.calcularPicos(this.bufGD);
    this.C.clips.forEach(c => this.colocarClip(c));
    this.dibujar();
    this.detalle();
    this.cambiado();
    if (estaba) this.reproducir(desde);
  }
}
