// Textos de CubeMix en español (los del HTML) e inglés.
// Los elementos con data-t="clave" guardan su texto en español al cargar; t("clave") sirve en JS.
"use strict";

const TEXTOS = {
  es: {
    motor_listo: "Motor listo", motor_cpu: "Motor listo (procesador, más lento)", motor_falta: "Falta preparar el motor",
    motor_actualizar: "Falta actualizar el motor", prep_titulo_act: "¡Hay que actualizar el motor!",
    prep_texto_act: "La versión nueva de CubeMix usa otras librerías de IA. Se descargan una vez; tus mashups no se tocan.",
    act_boton: "¡Versión {v}!", act_texto: "Se descarga ({mb} MB) y CubeMix se vuelve a abrir solo. Tus mashups, el motor y la IA no se tocan.",
    act_texto_web: "Esta copia no se puede actualizar sola: se abrirá la página de descarga.",
    act_si: "Actualizar ahora", act_web: "Abrir la página", act_no: "Más tarde", act_bajando: "Descargando la versión nueva…",
    act_reiniciando: "¡Listo! CubeMix se está volviendo a abrir…",
    act_reiniciando_web: "¡Listo! CubeMix se vuelve a abrir en otra ventana. Ya puedes cerrar esta.",
    act_hecha: "¡CubeMix actualizado a la {v}!", act_mal: "No se ha podido actualizar", act_sin_notas: "Mejoras y arreglos.",
    motor_mirando: "Mirando el motor…", sin_proyectos: "Todavía no hay mashups. ¡Crea el primero!",
    estado_nuevo: "Sin analizar", estado_analizado: "Listo para editar", estado_montado: "MP3 hecho",
    abrir: "Abrir", borrar: "Borrar", borrar_seguro: "¿Mover este mashup a la papelera de CubeMix?",
    sfh_mirando: "Mirando Song File Hub…", sfh_nadie: "¡Nadie lo ha subido todavía a Song File Hub!",
    sfh_existe: "Ya existe en Song File Hub:", sfh_error: "No he podido mirar Song File Hub",
    sfh_otros: "Otros mashups con esta canción:", ng_buscando: "Buscando…", ng_mal: "No encuentro esa canción",
    falta_letra: "Elige la canción con la voz", falta_gd: "Elige la canción base", tramo_mal: "El tramo no se entiende (usa minutos:segundos)",
    subiendo: "Cargando la canción…", subida_mal: "No se ha podido cargar esa canción",
    paso_cancion: "Canciones", paso_voz: "Voz con IA", paso_pistas: "Batería y bajo", paso_ritmo: "Pulso y compás",
    paso_letra: "Letra", paso_armonia: "Acordes y partes", paso_estirar: "Estirar la voz", paso_colocar: "Colocar frases",
    paso_vista: "Audio para escuchar", paso_tono: "Tono", paso_mezcla: "Mezcla", paso_exportar: "MP3", paso_verificar: "Comprobaciones",
    prog_analizar: "La IA está escuchando…", prog_montar: "Montando tu mashup…", prog_tono: "Cambiando el tono…",
    error: "Algo ha fallado", cancelado: "Cancelado",
    consejos: [
      "<b>Norma de oro:</b> la voz nunca cambia de tono. Si hace falta, se cambia la canción base entera.",
      "<b>Manda la canción base:</b> la voz se estira en el tiempo para ir clavada con su ritmo.",
      "El pulso y el compás se comprueban con <b>tres pruebas</b> a la vez: golpes, cambios de acorde y primera nota.",
      "El estribillo entra <b>como en la canción original</b> respecto al golpe de la parte.",
      "No hace falta llenar los drops de voz: a veces lo mejor es <b>dejar respirar</b> la música.",
      "Al terminar, CubeMix comprueba el <b>sync cada 10 segundos</b>, el pulso, la letra y el volumen.",
      "Puedes <b>arrastrar las frases</b> en la línea de tiempo y escucharlo al momento.",
    ],
    parte_drop: "DROP", parte_suave: "SUAVE", parte_media: "MEDIA", parte_intro: "INTRO", parte_final: "FINAL",
    zona_s: "Suave", zona_m: "Media", zona_d: "Drop",
    texto: "Letra", desde: "Trozo", compas: "Compás", zona: "Zona", volumen: "Volumen", eco: "Eco final",
    escuchar: "▶ Escuchar", dividir: "✂ Separar frases", quitar: "🗑 Quitar", acordes: "Acordes",
    estrofa: "estrofa", estribillo: "estribillo", pre: "pre-estribillo", base: "Base", voz_corta: "voz", velocidad_voz: "voz al", pruebas: "pruebas",
    compas_ok: "Compás comprobado", compas_duda: "Compás dudoso",
    guardado: "Guardado", tono_cambiando: "Cambiando el tono de la canción entera…",
    res_estructura: "Estructura", res_estructura_bien: "estribillos en el golpe, en orden", res_estructura_mal: "cosas que revisar abajo",
    est_golpe_fuera: "El estribillo no entra en el golpe de la parte", est_drop_sin_estribillo: "Este drop no empieza con el estribillo",
    est_trocito: "Un trocito suelto de letra pegado a otra frase", est_estribillo_cortado: "Un estribillo cortado a media frase",
    est_desordenado: "La letra va fuera de orden", est_choque: "La voz choca con los acordes",
    est_hueco_inicio: "Mucho rato sin voz al empezar", est_drop_vacio: "Un drop casi sin voz",
    est_hueco_antes_drop: "Silencio justo antes del drop", est_final: "El final se corta: falta eco o acaba muy tarde",
    est_sin_voz: "No hay ninguna frase colocada", no_pega: "Esta voz no pega mucho con la base: prueba otra canción u otro trozo",
    res_sync: "Sync con la base", res_duracion: "Misma duración", res_fuera: "Fuera del tramo", res_pulso: "Sílabas en el pulso",
    res_letra_c: "Se entiende la letra", res_lufs_c: "Volumen", res_igual: "igual", res_distinto: "cambia",
    res_maximo: "máximo", res_original: "en la canción original", res_muestras: "muestras",
    res_aviso: "Revisa los avisos", parte: "Parte", mashup: "Mashup", original: "Original", dif: "Dif.",
    esperado: "Letra", oido: "Lo que entiende Whisper",
    sin_voz: "Pon al menos una frase en la línea de tiempo",
    tono_ayuda: "La voz nunca cambia de tono: si hace falta, se cambia la canción base entera",
  },
  en: {
    motor_listo: "Engine ready", motor_cpu: "Engine ready (CPU, slower)", motor_falta: "The engine needs setting up",
    motor_actualizar: "The engine needs an update", prep_titulo_act: "The engine needs an update!",
    prep_texto_act: "The new version of CubeMix uses other AI libraries. They download once; your mashups stay as they are.",
    act_boton: "Version {v}!", act_texto: "It downloads ({mb} MB) and CubeMix reopens by itself. Your mashups, the engine and the AI stay as they are.",
    act_texto_web: "This copy can't update itself: the download page will open.",
    act_si: "Update now", act_web: "Open the page", act_no: "Later", act_bajando: "Downloading the new version…",
    act_reiniciando: "Done! CubeMix is reopening…",
    act_reiniciando_web: "Done! CubeMix reopens in another window. You can close this one.",
    act_hecha: "CubeMix updated to {v}!", act_mal: "Could not update", act_sin_notas: "Improvements and fixes.",
    act_novedades: "What's new",
    motor_mirando: "Checking the engine…", sin_proyectos: "No mashups yet. Make the first one!",
    estado_nuevo: "Not analysed", estado_analizado: "Ready to edit", estado_montado: "MP3 done",
    abrir: "Open", borrar: "Delete", borrar_seguro: "Move this mashup to CubeMix's bin?",
    sfh_mirando: "Checking Song File Hub…", sfh_nadie: "Nobody has uploaded it to Song File Hub yet!",
    sfh_existe: "Already on Song File Hub:", sfh_error: "Couldn't check Song File Hub",
    sfh_otros: "Other mashups with this song:", ng_buscando: "Searching…", ng_mal: "Can't find that song",
    falta_letra: "Choose the song with the vocals", falta_gd: "Choose the base song", tramo_mal: "Can't read the section (use minutes:seconds)",
    subiendo: "Loading the song…", subida_mal: "Couldn't load that song",
    paso_cancion: "Songs", paso_voz: "AI vocals", paso_pistas: "Drums & bass", paso_ritmo: "Beat & bar",
    paso_letra: "Lyrics", paso_armonia: "Chords & parts", paso_estirar: "Stretch vocals", paso_colocar: "Place phrases",
    paso_vista: "Preview audio", paso_tono: "Key", paso_mezcla: "Mix", paso_exportar: "MP3", paso_verificar: "Checks",
    prog_analizar: "The AI is listening…", prog_montar: "Building your mashup…", prog_tono: "Changing the key…",
    error: "Something went wrong", cancelado: "Cancelled",
    consejos: [
      "<b>Golden rule:</b> the vocals never change key. If needed, the whole base song changes key instead.",
      "<b>The base song leads:</b> the vocals are time-stretched to sit perfectly on its beat.",
      "Beat and bar are checked with <b>three tests</b> at once: drum hits, chord changes and the first note.",
      "The chorus comes in <b>just like in the original</b> relative to the section's downbeat.",
      "Drops don't need to be full of vocals: sometimes it's best to <b>let the music breathe</b>.",
      "At the end CubeMix checks the <b>sync every 10 seconds</b>, the beat, the lyrics and the loudness.",
      "You can <b>drag the phrases</b> on the timeline and hear it instantly.",
    ],
    parte_drop: "DROP", parte_suave: "SOFT", parte_media: "MID", parte_intro: "INTRO", parte_final: "END",
    zona_s: "Soft", zona_m: "Mid", zona_d: "Drop",
    texto: "Lyrics", desde: "Clip", compas: "Bar", zona: "Zone", volumen: "Volume", eco: "Echo",
    escuchar: "▶ Listen", dividir: "✂ Split phrases", quitar: "🗑 Remove", acordes: "Chords",
    estrofa: "verse", estribillo: "chorus", pre: "pre-chorus", base: "Base", voz_corta: "vocals", velocidad_voz: "vocals at", pruebas: "tests",
    compas_ok: "Bar checked", compas_duda: "Bar uncertain",
    guardado: "Saved", tono_cambiando: "Changing the key of the whole song…",
    res_estructura: "Structure", res_estructura_bien: "choruses on the hit, in order", res_estructura_mal: "things to check below",
    est_golpe_fuera: "The chorus doesn't come in on the part's hit", est_drop_sin_estribillo: "This drop doesn't start with the chorus",
    est_trocito: "A loose bit of lyrics stuck to another line", est_estribillo_cortado: "A chorus cut mid-line",
    est_desordenado: "The lyrics are out of order", est_choque: "The vocals clash with the chords",
    est_hueco_inicio: "A long time without vocals at the start", est_drop_vacio: "A drop with almost no vocals",
    est_hueco_antes_drop: "Silence right before the drop", est_final: "The ending is cut: no echo or it ends too late",
    est_sin_voz: "No lines placed", no_pega: "These vocals don't fit the base very well: try another song or part",
    res_sync: "Sync with the base", res_duracion: "Same length", res_fuera: "Outside the section", res_pulso: "Syllables on the beat",
    res_letra_c: "Lyrics are clear", res_lufs_c: "Loudness", res_igual: "identical", res_distinto: "changed",
    res_maximo: "max", res_original: "in the original song", res_muestras: "samples",
    res_aviso: "Check the warnings", parte: "Part", mashup: "Mashup", original: "Original", dif: "Diff.",
    esperado: "Lyrics", oido: "What Whisper hears",
    sin_voz: "Put at least one phrase on the timeline",
    // textos del HTML
    lema: "Put the <b>vocals</b> of one song on the <b>music</b> of another. Free, with AI on your PC.",
    uso_fiesta: "Party mashups", uso_edits: "Music for edits and videos", uso_versiones: "Covers and remixes", uso_gd: "Geometry Dash NONGs",
    base_nota: "The song that brings the music and the beat. The vocals adapt to it.",
    tono_ayuda: "The vocals never change key: if needed, the whole base song changes key",
    res_nota_gd: "🎮 In Geometry Dash, use it as the NONG for the level's song.",
    nuevo: "New mashup!", prep_titulo: "CubeMix needs setting up!",
    prep_texto: "The first time, CubeMix downloads its AI engine and models (about 10 GB with an NVIDIA card, about 6 GB without). It only happens once and everything stays inside the CubeMix folder.",
    prep_boton: "Set up!", nuevo_titulo: "New mashup", paso1: "The base song (the music)", tab_ng: "🎮 Geometry Dash", tab_mp3: "My file",
    buscar: "Search", ng_nota: "The Newgrounds ID of the level's song. CubeMix downloads it just like the game does.",
    elegir: "Choose…", ruta_ph: "File path…", paso2: "The song with the vocals", titulo_letra: "Title (artist - song)",
    idioma_letra: "Lyrics language", auto: "Detect", letra_nota: "Use your own audio file. CubeMix doesn't download from YouTube.",
    paso3: "Just one part (optional)", tramo_usar: "Only put vocals on part of the base", tramo_nota: "Outside that part the base song stays identical (for example, the part a level or a video uses).",
    paso4: "Name", nombre_mashup: "Mashup name", sfh_espera: "Pick both songs and I'll check Song File Hub",
    analizar: "Analyse!", prog_titulo: "The AI is listening…", cancelar: "Cancel", tono_gd: "Base song key",
    propuesta: "Auto placement", montar: "Build MP3", frase_sel: "Selected phrase",
    frase_nada: "Click a phrase on the timeline. Drag it to move it bar by bar.", biblioteca: "Lyric clips",
    biblioteca_nota: "Drag a clip onto the timeline: its downbeat lands on the bar where you drop it.",
    ley_bien: "Fits the chords", ley_medio: "So-so", ley_mal: "Clashes", res_titulo: "Mashup ready!",
    abrir_carpeta: "Open folder", volver_editar: "Back to the timeline",
    res_nota: "It starts and lasts exactly like the base song (0 ms sync): you can drop it in its place anywhere.",
    res_lufs: "Loudness per part", res_letra: "Can you understand the lyrics?",
  },
};

let IDIOMA = localStorage.getItem("cubemix.idioma") || ((navigator.language || "es").startsWith("es") ? "es" : "en");

function t(clave, vars) {
  let s = (TEXTOS[IDIOMA] && TEXTOS[IDIOMA][clave]) ?? TEXTOS.es[clave] ?? clave;
  if (vars && typeof s === "string") for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, v);
  return s;
}

function aplicarTextos(raiz = document) {
  raiz.querySelectorAll("[data-t]").forEach(el => {
    const k = el.dataset.t;
    if (!(k in TEXTOS.es)) TEXTOS.es[k] = el.innerHTML;
    el.innerHTML = t(k);
  });
  raiz.querySelectorAll("[data-t-title]").forEach(el => { el.title = t(el.dataset.tTitle); });
  raiz.querySelectorAll("[data-t-ph]").forEach(el => {
    const k = el.dataset.tPh;
    if (!(k in TEXTOS.es)) TEXTOS.es[k] = el.placeholder;
    el.placeholder = t(k);
  });
  document.documentElement.lang = IDIOMA;
}
