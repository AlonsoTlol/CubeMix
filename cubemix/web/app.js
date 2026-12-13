// CubeMix: pantallas, formularios, progreso del motor e informe final.
"use strict";

const CLAVE = new URLSearchParams(location.search).get("clave") || "";
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

async function api(metodo, datos = {}) {
  const r = await fetch("/api/" + metodo, {
    method: "POST", headers: { "Content-Type": "application/json", "X-CubeMix": CLAVE }, body: JSON.stringify(datos),
  });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

function aviso(texto, mal = false) {
  const el = document.createElement("div");
  el.className = "toast" + (mal ? " mal" : "");
  el.textContent = texto;
  $("#avisos").appendChild(el);
  setTimeout(() => { el.style.transition = "opacity .5s"; el.style.opacity = 0; setTimeout(() => el.remove(), 500); }, mal ? 7000 : 3200);
}

function escapar(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

function leerTiempo(s) {
  s = String(s || "").trim().replace(",", ".");
  if (!s) return null;
  const p = s.split(":").map(Number);
  if (p.some(isNaN)) return NaN;
  return p.length === 1 ? p[0] : p.length === 2 ? p[0] * 60 + p[1] : p[0] * 3600 + p[1] * 60 + p[2];
}

const PASOS = {
  analizar: ["cancion", "voz", "pistas", "ritmo", "letra", "armonia", "estirar", "colocar", "vista"],
  montar: ["tono", "voz", "mezcla", "exportar", "verificar"],
  tono: ["tono"],
};

const App = {
  pantalla: "inicio",
  motor: null,
  proyecto: null,
  gd: { modo: "archivo", info: null },

  iniciar() {
    aplicarTextos();
    this.nombreGrande();
    this.linea = new Linea(this);
    this.eventos();
    this.enlazar();
    this.irA("inicio");
    // para capturas y pruebas: ?abrir=<id> abre un proyecto (y &resultado su informe)
    const q = new URLSearchParams(location.search);
    if (q.get("abrir")) setTimeout(() => this.abrirProyecto(q.get("abrir")).then(() => { if (q.has("resultado")) this.mostrarResultado(); }), 300);
    // al abrir, el motor se revisa unos segundos ("comprobar"): eso no es un trabajo que enseñar
    api("estado").then(e => { this.ventana = e.ventana; if (e.motor) this.estadoMotor(e.motor); if (e.ocupado && e.trabajo && e.trabajo.accion !== "comprobar") this.mostrarProgreso(e.trabajo.accion); if (e.preparando) { this.irA("preparar"); $("#b-preparar").disabled = true; }
      if (e.actualizacion) this.hayActualizacion(e.actualizacion);
      if (e.actualizando) this.mostrarDescarga();
      if (e.actualizada) this.avisoActualizada(e.actualizada); });
    let ci = 0;
    setInterval(() => { const c = t("consejos"); const el = $("#consejo"); el.style.opacity = 0; setTimeout(() => { el.innerHTML = "💡 " + c[ci++ % c.length]; el.style.opacity = 1; }, 400); }, 7000);
    $("#consejo").innerHTML = "💡 " + t("consejos")[0];
  },

  nombreGrande() {
    $("#nombre-grande").innerHTML = [..."CubeMix"].map((l, i) => `<span class="${i >= 4 ? "b" : ""}" style="animation-delay:${i * 0.12}s">${l}</span>`).join("");
  },

  irA(p) {
    if (this.pantalla === "editor" && p !== "editor") this.linea.parar();
    this.pantalla = p;
    $$(".pantalla").forEach(s => s.classList.toggle("activa", s.id === "p-" + p));
    if (p === "inicio") this.cargarProyectos();
    if (p === "editor") requestAnimationFrame(() => this.linea.dibujar());
  },

  // ------------------------------------------------------------------ eventos del motor
  eventos() {
    const es = new EventSource("/eventos");
    es.onmessage = m => this.evento(JSON.parse(m.data));
  },

  evento(ev) {
    if (ev.evento === "motor") return this.estadoMotor(ev);
    if (ev.evento === "actualizacion") return this.hayActualizacion(ev);
    if (ev.evento === "actualizando") return this.eventoActualizando(ev);
    const trabajo = ev.trabajo;
    if (trabajo === "comprobar") return;
    if (trabajo === "preparar") return this.eventoPreparar(ev);
    if (ev.evento === "paso") {
      $("#prog-texto").textContent = IDIOMA === "es" ? ev.texto : t("paso_" + ev.id);
      const lista = PASOS[trabajo] || [];
      const i = lista.indexOf(ev.id);
      $$("#prog-pasos .p").forEach((el, j) => { el.classList.toggle("hecho", j < i); el.classList.toggle("ahora", j === i); el.querySelector(".e").textContent = j < i ? "✓" : j === i ? "★" : ""; });
    } else if (ev.evento === "progreso") {
      this.barra("prog", ev.valor);
    } else if (ev.evento === "aviso") {
      aviso(ev.texto);
    } else if (ev.evento === "fin") {
      this.barra("prog", 1);
      $$("#prog-pasos .p").forEach(el => { el.classList.add("hecho"); el.classList.remove("ahora"); el.querySelector(".e").textContent = "✓"; });
      this.alAcabar(trabajo, ev);
    } else if (ev.evento === "error") {
      aviso(t("error") + ": " + ev.texto, true);
      console.error(ev.detalle || ev.texto);
      if (this.proyecto && this.pantalla === "progreso") this.abrirProyecto(this.proyecto.id, true);
      else if (this.pantalla === "progreso") this.irA("inicio");
    }
  },

  async alAcabar(trabajo, ev) {
    const pid = ev.proyecto || (this.proyecto && this.proyecto.id);
    if (trabajo === "analizar") { Confeti.lanzar(80); await this.abrirProyecto(pid); }
    else if (trabajo === "tono") {
      this.irA("editor");
      await this.linea.cambiarTono(ev.resultado.transporte);
      this.pintarTono();
    } else if (trabajo === "montar") { await this.abrirProyecto(pid, true); this.mostrarResultado(); }
  },

  barra(pref, v) {
    const pc = Math.round(v * 100);
    $(`#${pref}-porc`).textContent = pc + "%";
    $(`#${pref}-pista .lleno`).style.width = pc + "%";
    $(`#${pref}-pista .rueda`).style.left = pc + "%";
  },

  mostrarProgreso(accion) {
    const titulos = { analizar: "prog_analizar", montar: "prog_montar", tono: "prog_tono" };
    $("#prog-titulo").textContent = t(titulos[accion] || "prog_analizar");
    $("#prog-pasos").innerHTML = (PASOS[accion] || []).map(p => `<div class="p"><span class="e"></span>${t("paso_" + p)}</div>`).join("");
    $("#prog-texto").textContent = "";
    this.barra("prog", 0);
    const pista = $("#prog-pista");
    pista.querySelectorAll(".notita").forEach(x => x.remove());
    for (let i = 1; i < 6; i++) {
      const s = document.createElement("div");
      s.className = "notita"; s.textContent = "♪♫♬"[i % 3];
      s.style.left = (i * 16 + Math.random() * 6) + "%"; s.style.animationDelay = (i * .23) + "s";
      pista.appendChild(s);
    }
    this.irA("progreso");
  },

  // ------------------------------------------------------------------ motor y "Preparar"
  estadoMotor(m) {
    this.motor = m;
    const chip = $("#chip-motor");
    chip.className = "chip " + (m.instalado ? (m.cuda ? "ok" : "aviso") : "mal");
    chip.innerHTML = `<span class="punto"></span>${escapar(m.instalado ? (m.cuda ? `${t("motor_listo")} · ${m.grafica}` : t("motor_cpu")) : t(m.actualizar ? "motor_actualizar" : "motor_falta"))}`;
    // tras una actualización que cambia las librerías, "Preparar" dice que es para actualizar
    const pt = $("#p-preparar .titulo"), px = $("#p-preparar p[data-t]");
    pt.dataset.t = m.actualizar ? "prep_titulo_act" : "prep_titulo"; pt.innerHTML = t(pt.dataset.t);
    px.dataset.t = m.actualizar ? "prep_texto_act" : "prep_texto"; px.innerHTML = t(px.dataset.t);
    if (!m.instalado && this.pantalla === "inicio") this.irA("preparar");
  },

  eventoPreparar(ev) {
    if (this.pantalla !== "preparar") this.irA("preparar");
    if (ev.evento === "progreso") { this.barra("prep", ev.valor); if (ev.detalle) $("#prep-detalle").textContent = ev.detalle; }
    if (ev.evento === "paso") $("#prep-detalle").textContent = ev.texto;
    if (ev.evento === "aviso") $("#prep-grafica").textContent = ev.texto;
    if (ev.evento === "error") { aviso(ev.texto, true); $("#b-preparar").disabled = false; }
    if (ev.evento === "fin") { Confeti.lanzar(); this.barra("prep", 1); setTimeout(() => this.irA("inicio"), 1500); }
  },

  // ------------------------------------------------------------------ actualizaciones
  hayActualizacion(a) {
    this.act = a;
    $("#b-actualizar-t").textContent = t("act_boton", { v: a.version });
    $("#b-actualizar").classList.remove("oculto");
  },

  abrirActualizacion() {
    const a = this.act;
    if (!a) return;
    $("#act-titulo").textContent = "CubeMix " + a.version;
    // las notas de GitHub vienen en Markdown: se enseñan como texto, sin almohadillas ni asteriscos
    $("#act-notas").textContent = (a.notas || "").replace(/^#+\s*/gm, "").replace(/\*\*|__/g, "").trim() || t("act_sin_notas");
    $("#act-texto").textContent = a.instalable ? t("act_texto", { mb: a.megas }) : t("act_texto_web");
    $("#b-act-si-t").textContent = a.instalable ? t("act_si") : t("act_web");
    $("#act-progreso").classList.add("oculto");
    $("#act-botones").classList.remove("oculto");
    $("#velo-act").classList.remove("oculto");
  },

  async actualizarYa() {
    $("#b-act-si").disabled = true;
    const r = await api("actualizar").catch(e => ({ ok: false, error: e.message }));
    $("#b-act-si").disabled = false;
    if (!r.ok) return aviso(r.error, true);
    if (r.pagina) return $("#velo-act").classList.add("oculto");
    this.mostrarDescarga();
  },

  mostrarDescarga() {
    this.abrirActualizacion();
    $("#act-texto").textContent = t("act_bajando");
    $("#act-botones").classList.add("oculto");
    $("#act-progreso").classList.remove("oculto");
  },

  eventoActualizando(ev) {
    if (ev.error) {
      aviso(t("act_mal") + ": " + ev.error, true);
      return this.abrirActualizacion();
    }
    if ($("#velo-act").classList.contains("oculto") || $("#act-progreso").classList.contains("oculto")) this.mostrarDescarga();
    this.barra("act", ev.valor || 0);
    if (ev.reiniciando) $("#act-texto").textContent = t(this.ventana ? "act_reiniciando" : "act_reiniciando_web");
  },

  avisoActualizada(r) {
    if (r.hecha) { aviso(t("act_hecha", { v: r.hecha })); Confeti.lanzar(); }
    else if (r.error) aviso(t("act_mal") + ": " + r.error, true);
  },

  // ------------------------------------------------------------------ inicio
  async cargarProyectos() {
    const lista = await api("proyectos");
    const caja = $("#lista-proyectos");
    if (!lista.length) { caja.innerHTML = `<div class="vacio">${t("sin_proyectos")}</div>`; return; }
    caja.innerHTML = "";
    for (const p of lista) {
      const el = document.createElement("div");
      el.className = "tarjeta";
      const estado = { nuevo: "aviso", analizado: "cian", montado: "ok" }[p.estado] || "";
      el.innerHTML = `<div class="t1"></div><div class="t2"><span class="g"></span> <span class="x">×</span> <span class="l"></span></div>
        <span class="chip ${estado}"><span class="punto"></span>${t("estado_" + p.estado)}</span> <span class="chip">${escapar(p.creado)}</span>
        <button class="boton peque rojo borrar" title="${t("borrar")}">🗑</button>`;
      el.querySelector(".t1").textContent = p.nombre;
      el.querySelector(".g").textContent = p.gd || "?";
      el.querySelector(".l").textContent = p.letra || "?";
      el.onclick = () => this.abrirProyecto(p.id);
      el.querySelector(".borrar").onclick = async e => {
        e.stopPropagation();
        if (!confirm(t("borrar_seguro"))) return;
        await api("borrar", { id: p.id });
        this.cargarProyectos();
      };
      caja.appendChild(el);
    }
  },

  async abrirProyecto(pid, quedarse = false) {
    const d = await api("proyecto", { id: pid });
    this.proyecto = d.proyecto;
    this.datos = d;
    if (!d.analisis) {
      if (quedarse) { this.irA("inicio"); return; }
      this.mostrarProgreso("analizar");
      const r = await api("analizar", { id: pid });
      if (!r.ok) aviso(r.error, true);
      return;
    }
    if (quedarse && d.informe && this.pantalla !== "editor") { /* lo enseña mostrarResultado */ }
    $("#ed-nombre").textContent = this.proyecto.nombre;
    const A = d.analisis;
    const g = A.gd.rejilla, v = A.voz.rejilla;
    $("#ed-bpm").innerHTML = `${escapar(t("base"))} ${g.bpm.toFixed(2)} BPM · ${escapar(t("velocidad_voz"))} ${(A.mapa.velocidad * 100).toFixed(1)}% (${v.bpm.toFixed(2)})`;
    const ok = g.confianza !== "baja" && v.confianza !== "baja";
    $("#ed-compas").className = "chip " + (ok ? "ok" : "aviso");
    $("#ed-compas").innerHTML = `<span class="punto"></span>${ok ? t("compas_ok") : t("compas_duda")} · ${g.pruebas.coinciden}/3 + ${v.pruebas.coinciden}/3 ${t("pruebas")}`;
    this.irA("editor");
    await this.linea.cargar(pid, A, d.colocacion);
    if (d.colocacion && d.colocacion.aviso === "no_pega" && !d.colocacion.editada) aviso(t("no_pega"), true);
    this.pintarTono();
    if (d.informe && quedarse) return;
  },

  pintarTono() {
    const s = this.linea.C.transporte | 0, A = this.datos.analisis;
    $("#ed-tono").textContent = (s > 0 ? "+" : "") + s;
    const mover = (nom, n) => { const m = nom.endsWith("m"); const i = NOMBRES_NOTA.indexOf(m ? nom.slice(0, -1) : nom); return NOMBRES_NOTA[((i + n) % 12 + 12) % 12] + (m ? "m" : ""); };
    $("#ed-tonos").textContent = `${t("base")} ${mover(A.gd.tono.nombre, s)} · ${t("voz_corta")} ${A.voz.tono.nombre}`;
  },

  async cambiarTono(d) {
    const s = Math.max(-6, Math.min(6, (this.linea.C.transporte | 0) + d));
    const nombre = `gd_t${s >= 0 ? "+" : ""}${s}.wav`;
    const d2 = await api("proyecto", { id: this.proyecto.id });
    if (d2.vistas.includes(nombre)) { await this.linea.cambiarTono(s); this.pintarTono(); return; }
    aviso(t("tono_cambiando"));
    this.mostrarProgreso("tono");
    const r = await api("tono", { id: this.proyecto.id, semitonos: s });
    if (!r.ok) { aviso(r.error, true); this.irA("editor"); }
  },

  guardarColocacion(C) {
    clearTimeout(this._guardar);
    this._guardar = setTimeout(() => api("guardar_colocacion", { id: this.proyecto.id, colocacion: C }).catch(e => aviso(e.message, true)), 350);
  },

  reloj(t0) { $("#ed-reloj").textContent = tiempoBonito(t0); },
  botonPlay(on) { $("#b-play").textContent = on ? "❚❚" : "▶"; },

  // ------------------------------------------------------------------ nuevo mashup
  enlazar() {
    $$("[data-ir]").forEach(el => el.onclick = () => this.irA(el.dataset.ir));
    $("#b-idioma").onclick = () => {
      IDIOMA = IDIOMA === "es" ? "en" : "es";
      localStorage.setItem("cubemix.idioma", IDIOMA);
      $("#b-idioma").textContent = IDIOMA === "es" ? "EN" : "ES";
      aplicarTextos();
      if (this.motor) this.estadoMotor(this.motor);
      if (this.act) this.hayActualizacion(this.act);
      if (this.pantalla === "inicio") this.cargarProyectos();
      if (this.pantalla === "nuevo" && this.ultimoSFH) this.pintarSFH(this.ultimoSFH);
      if (this.pantalla === "resultado") this.mostrarResultado(true);
      if (this.linea.A) { this.linea.dibujar(); this.linea.pintarClips(); this.linea.biblioteca(); this.linea.detalle(); }
    };
    $("#b-idioma").textContent = IDIOMA === "es" ? "EN" : "ES";
    $("#b-nuevo").onclick = () => { this.limpiarNuevo(); this.irA("nuevo"); };
    $("#b-actualizar").onclick = () => this.abrirActualizacion();
    $("#b-act-si").onclick = () => this.actualizarYa();
    $("#b-act-no").onclick = () => $("#velo-act").classList.add("oculto");
    $("#b-preparar").onclick = async () => { $("#b-preparar").disabled = true; const r = await api("preparar"); if (!r.ok) { aviso(r.error, true); $("#b-preparar").disabled = false; } };
    $$("#tabs-gd button").forEach(b => b.onclick = () => {
      $$("#tabs-gd button").forEach(x => x.classList.toggle("on", x === b));
      this.gd.modo = b.dataset.v;
      $("#gd-ng").classList.toggle("oculto", b.dataset.v !== "ng");
      $("#gd-archivo").classList.toggle("oculto", b.dataset.v !== "archivo");
      $("#sfh").classList.toggle("oculto", b.dataset.v !== "ng");      // Song File Hub es solo para GD
      this.gd.info = null; $("#ficha-gd").innerHTML = "";
      if (b.dataset.v === "archivo" && $("#gd-ruta").value.trim()) this.alCambiarRuta("gd-ruta");
      if (b.dataset.v === "ng" && $("#ng-id").value.trim()) this.buscarNG();
      this.validar();
    });
    $("#b-ng").onclick = () => this.buscarNG();
    $("#ng-id").onkeydown = e => { if (e.key === "Enter") this.buscarNG(); };
    $$("[data-elegir]").forEach(b => b.onclick = async () => {
      const r = await api("elegir_archivo");
      if (r.ruta) { $("#" + b.dataset.elegir).value = r.ruta; this.alCambiarRuta(b.dataset.elegir); }
      else if (r.motivo === "sin_ventana") this.subirArchivo(b.dataset.elegir);
    });
    ["gd-ruta", "letra-ruta"].forEach(id => $("#" + id).addEventListener("change", () => this.alCambiarRuta(id)));
    $("#letra-titulo").addEventListener("change", () => { this.nombreAuto(); this.mirarSFH(); });
    $("#tramo-on").onchange = e => { $("#tramo-ini").disabled = $("#tramo-fin").disabled = !e.target.checked; };
    $("#b-analizar").onclick = () => this.crear();
    $("#b-cancelar").onclick = async () => { await api("cancelar"); aviso(t("cancelado")); this.irA(this.proyecto && this.datos && this.datos.analisis ? "editor" : "inicio"); };
    // editor
    $("#b-play").onclick = () => this.linea.alternar();
    $("#b-stop").onclick = () => { this.linea.parar(); this.linea.pos = this.datos.analisis.tramo[0]; this.linea.moverCabezal(); this.reloj(this.linea.pos); };
    $("#b-zoom-mas").onclick = () => this.linea.zoom(1.4);
    $("#b-zoom-menos").onclick = () => this.linea.zoom(1 / 1.4);
    $("#b-tono-mas").onclick = () => this.cambiarTono(1);
    $("#b-tono-menos").onclick = () => this.cambiarTono(-1);
    $("#b-propuesta").onclick = async () => {
      const r = await api("restaurar_propuesta", { id: this.proyecto.id });
      const s0 = this.linea.C.transporte;
      this.linea.C = r.colocacion; this.linea.sel = null;
      if (r.colocacion.transporte !== s0) await this.linea.cambiarTono(r.colocacion.transporte);
      this.linea.pintarClips(); this.linea.biblioteca(); this.linea.detalle(); this.pintarTono();
    };
    $("#b-montar").onclick = async () => {
      if (!this.linea.C.clips.length) return aviso(t("sin_voz"), true);
      clearTimeout(this._guardar);
      await api("guardar_colocacion", { id: this.proyecto.id, colocacion: this.linea.C });
      this.linea.parar();
      this.mostrarProgreso("montar");
      const r = await api("montar", { id: this.proyecto.id });
      if (!r.ok) { aviso(r.error, true); this.irA("editor"); }
    };
    $("#b-volver").onclick = () => this.irA("editor");
    $("#b-carpeta").onclick = () => api("abrir_carpeta", { id: this.proyecto.id });
    addEventListener("keydown", e => {
      if (this.pantalla !== "editor" || ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      if (e.code === "Space") { e.preventDefault(); this.linea.alternar(); }
      if ((e.key === "Delete" || e.key === "Backspace") && this.linea.sel) this.linea.quitar(this.linea.sel);
    });
  },

  limpiarNuevo() {
    this.gd.info = null;
    ["ng-id", "gd-ruta", "letra-ruta", "letra-titulo", "nombre", "tramo-ini", "tramo-fin"].forEach(id => $("#" + id).value = "");
    $("#ficha-gd").innerHTML = "";
    $("#tramo-on").checked = false; $("#tramo-ini").disabled = $("#tramo-fin").disabled = true;
    this.ultimoSFH = null;
    $("#sfh").innerHTML = `<span class="chip">${t("sfh_espera")}</span>`;
    $("#tabs-gd button").click();                 // empieza en "Mi archivo"
    this._nombreTocado = false;
    this.validar();
  },

  async buscarNG() {
    const id = $("#ng-id").value.trim();
    if (!/^\d+$/.test(id)) return;
    $("#ficha-gd").innerHTML = `<span class="chip">${t("ng_buscando")}</span>`;
    try {
      const i = await api("newgrounds", { id: +id });
      this.gd.info = i;
      $("#ficha-gd").innerHTML = `<div class="ficha"><div class="disco"></div><div><div class="nom"></div><div class="art"></div></div><span class="chip ok" style="margin-left:auto">ID ${i.id}</span></div>`;
      $("#ficha-gd .nom").textContent = i.titulo;
      $("#ficha-gd .art").textContent = i.artista;
      this.nombreAuto(); this.mirarSFH();
    } catch (e) { $("#ficha-gd").innerHTML = `<span class="chip mal">${t("ng_mal")}</span>`; }
    this.validar();
  },

  /** En el navegador (Linux, o Mac sin ventana propia) no hay ruta: se manda la canción a CubeMix. */
  subirArchivo(id) {
    const inp = document.createElement("input");
    inp.type = "file";
    inp.accept = "audio/*,.mp3,.ogg,.wav,.flac,.m4a,.opus,.aac";
    inp.onchange = async () => {
      const f = inp.files[0];
      if (!f) return;
      aviso(t("subiendo"));
      try {
        const r = await fetch("/subir?nombre=" + encodeURIComponent(f.name),
          { method: "POST", headers: { "X-CubeMix": CLAVE }, body: f });
        const j = await r.json();
        if (!r.ok || !j.ruta) throw new Error(j.error || r.status);
        $("#" + id).value = j.ruta;
        this.alCambiarRuta(id);
      } catch (e) { aviso(t("subida_mal"), true); }
    };
    inp.click();
  },

  alCambiarRuta(id) {
    const ruta = $("#" + id).value.trim();
    const base = ruta.split(/[\\/]/).pop().replace(/\.[^.]+$/, "");
    if (id === "letra-ruta" && !$("#letra-titulo").value) $("#letra-titulo").value = base;
    if (id === "gd-ruta") {
      this.gd.info = ruta ? { titulo: base, artista: "" } : null;
      $("#ficha-gd").innerHTML = ruta ? `<div class="ficha"><div class="disco"></div><div><div class="nom"></div></div></div>` : "";
      if (ruta) $("#ficha-gd .nom").textContent = base;
    }
    this.nombreAuto(); this.mirarSFH(); this.validar();
  },

  nombreAuto() {
    if (this._nombreTocado) return;
    const g = this.gd.info ? this.gd.info.titulo : "";
    const l = ($("#letra-titulo").value || "").split(" - ").pop();
    if (g && l) $("#nombre").value = `${g} x ${l}`;
  },

  async mirarSFH() {
    const l = $("#letra-titulo").value.trim();
    if (this.gd.modo !== "ng" || !this.gd.info || !l) return;
    const caja = $("#sfh");
    caja.innerHTML = `<span class="chip">${t("sfh_mirando")}</span>`;
    try {
      const r = await api("sfh", { id: this.gd.info.id || null, titulo_gd: this.gd.info.titulo, titulo_letra: l.split(" - ").pop() });
      if (!r.ok) throw new Error(r.error);
      this.ultimoSFH = r;
      this.pintarSFH(r);
    } catch (e) { this.ultimoSFH = null; caja.innerHTML = `<span class="chip mal">${t("sfh_error")}</span>`; }
  },

  pintarSFH(r) {
    const caja = $("#sfh");
    if (r.mismo_mashup.length) {
      caja.innerHTML = `<span class="chip aviso"><span class="punto"></span>${t("sfh_existe")}</span><div class="lista"></div>`;
      caja.querySelector(".lista").innerHTML = r.mismo_mashup.map(x => `<div>🎵 ${escapar(x.songName)} <span style="opacity:.7">(${escapar(x.name)}, ${x.downloads ?? 0} ⬇)</span></div>`).join("");
    } else {
      caja.innerHTML = `<span class="chip ok"><span class="punto"></span>${t("sfh_nadie")}</span>` +
        (r.ejemplos.length ? `<div class="lista"><div>${t("sfh_otros")}</div>${r.ejemplos.map(x => `<div>🎵 ${escapar(x.songName)}</div>`).join("")}</div>` : "");
    }
  },

  validar() {
    const gdOk = this.gd.modo === "ng" ? !!(this.gd.info && this.gd.info.id) : !!$("#gd-ruta").value.trim();
    $("#b-analizar").disabled = !(gdOk && $("#letra-ruta").value.trim());
  },

  async crear() {
    let tramo = null;
    if ($("#tramo-on").checked) {
      const a = leerTiempo($("#tramo-ini").value), b = leerTiempo($("#tramo-fin").value);
      if (a == null || b == null || isNaN(a) || isNaN(b) || b <= a) return aviso(t("tramo_mal"), true);
      tramo = [a, b];
    }
    const gd = this.gd.modo === "ng" ? { newgrounds: this.gd.info.id, titulo: this.gd.info.titulo, artista: this.gd.info.artista }
                                      : { archivo: $("#gd-ruta").value.trim() };
    const letra = { archivo: $("#letra-ruta").value.trim(), titulo: $("#letra-titulo").value.trim() || undefined, idioma: $("#letra-idioma").value || undefined };
    try {
      const r = await api("crear", { nombre: $("#nombre").value.trim(), gd, letra, tramo });
      if (!r.ok) return aviso(r.error, true);
      this.proyecto = { id: r.id };
      this.datos = null;
      this.mostrarProgreso("analizar");
      const r2 = await api("analizar", { id: r.id });
      if (!r2.ok) aviso(r2.error, true);
    } catch (e) { aviso(e.message, true); }
  },

  // ------------------------------------------------------------------ resultado
  mostrarResultado(soloTextos = false) {
    const I = this.datos.informe;
    if (!I) return;
    if (!soloTextos) {
      this.irA("resultado");
      $("#res-audio").src = `/p/${encodeURIComponent(this.proyecto.id)}/salida/${encodeURIComponent(I.archivo)}?v=${Date.now()}`;
      if (new URLSearchParams(location.search).has("silencio")) $("#res-audio").muted = true;
    }
    $("#res-archivo").textContent = "💿 " + I.archivo;
    $("#res-nota-gd").classList.toggle("oculto", !(this.proyecto.gd && this.proyecto.gd.newgrounds));
    $("#res-trofeo").textContent = I.todo_ok ? "🏆" : "🔧";
    $("#res-titulo").textContent = I.todo_ok ? t("res_titulo") : t("res_aviso");
    const pc = v => v == null ? "–" : Math.round(v * 100) + "%";
    const s = I.silabas || {};
    const tarjetas = [
      { ok: I.sync_ok, t: t("res_sync"), v: `${I.desfase_ms.maximo} ms`, d: `${t("res_maximo")} · ${I.desfase_ms.cada_10s.length} × 10 s`, ico: "🎯" },
      { ok: I.muestras.iguales, t: t("res_duracion"), v: I.muestras.iguales ? "✓" : "✗", d: `${I.muestras.mashup} / ${I.muestras.gd} ${t("res_muestras")}`, ico: "⏱" },
      { ok: I.fuera_ok, t: t("res_fuera"), v: I.fuera_ok ? t("res_igual") : t("res_distinto"), d: `${I.fuera_del_tramo_db ?? "–"} dB`, ico: "🛡️" },
      { ok: I.silabas_ok, t: t("res_pulso"), v: pc(s.mashup && s.mashup.en_pulso), d: `${pc(s.original && s.original.en_pulso)} ${t("res_original")}`, ico: "🥁" },
      I.letra ? { ok: I.letra_ok, t: t("res_letra_c"), v: pc(I.letra.se_entiende), d: "Whisper", ico: "🎤" } : null,
      { ok: I.lufs_ok, t: t("res_lufs_c"), v: I.lufs_ok ? "✓" : "⚠", d: `pico ${I.pico}`, ico: "🔊" },
      I.estructura ? { ok: I.estructura_ok, t: t("res_estructura"), v: I.estructura_ok ? "✓" : String(I.estructura.length),
        d: I.estructura_ok ? t("res_estructura_bien") : t("res_estructura_mal"), ico: "🧩" } : null,
    ].filter(Boolean);
    const av = I.estructura || [];
    $("#res-estructura").classList.toggle("oculto", !av.length);
    $("#res-estructura").innerHTML = av.map(x => `<div class="aviso-e">⚠ ${escapar(t("est_" + x.id))} <span class="chip">${escapar(t("compas"))} ${x.compas}</span></div>`).join("");
    $("#res-compr").innerHTML = tarjetas.map(x => `<div class="compr ${x.ok ? "" : "aviso"}"><span class="ico">${x.ico}</span><div class="t">${escapar(x.t)}</div><div class="v">${escapar(x.v)}</div><div class="d">${escapar(x.d)}</div></div>`).join("");
    $("#res-lufs").innerHTML = `<table class="tabla"><tr><th>${t("parte")}</th><th>s</th><th>${t("mashup")}</th><th>${t("original")}</th><th>${t("dif")}</th></tr>` +
      I.lufs.map(f => `<tr><td>${t("parte_" + f.parte)}</td><td>${tiempoBonito(f.ini)}</td><td>${f.mashup}</td><td>${f.original}</td><td>${f.diferencia > 0 ? "+" : ""}${f.diferencia}</td></tr>`).join("") + "</table>";
    $("#res-letra").innerHTML = I.letra ? `<table class="tabla"><tr><th>${t("esperado")}</th><th>${t("oido")}</th><th></th></tr>` +
      I.letra.trozos.map(x => `<tr><td>${escapar(x.esperado)}</td><td>${escapar(x.oido)}</td><td>${Math.round(x.se_entiende * 100)}%</td></tr>`).join("") + "</table>" : "–";
    if (I.todo_ok && !soloTextos) Confeti.lanzar(220);
  },
};

addEventListener("DOMContentLoaded", () => App.iniciar());
$("#nombre") && $("#nombre").addEventListener("input", () => { App._nombreTocado = true; });
