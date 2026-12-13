// Fondo animado (notas, discos, ondas y ecualizadores flotando con brillo) y confeti.
"use strict";

const Fondo = (() => {
  const cv = document.getElementById("cielo");
  const cx = cv.getContext("2d");
  const COLORES = ["#3ef2ff", "#ff4fd8", "#ffd23f", "#7dff5a", "#8b5cff"];
  let cosas = [], estrellas = [], W = 0, H = 0, pulso = 0;

  function medir() {
    W = cv.width = innerWidth * devicePixelRatio;
    H = cv.height = innerHeight * devicePixelRatio;
    estrellas = Array.from({ length: 90 }, () => ({ x: Math.random() * W, y: Math.random() * H * 0.7, r: Math.random() * 1.6 + .4, f: Math.random() * 6 }));
  }

  function nueva(y) {
    const tipos = ["nota", "nota", "disco", "onda", "ecualizador", "rombo"];
    return {
      tipo: tipos[Math.floor(Math.random() * tipos.length)],
      x: Math.random() * W, y: y ?? H + 60, t: (14 + Math.random() * 30) * devicePixelRatio,
      v: (.15 + Math.random() * .45) * devicePixelRatio, rot: Math.random() * 6, vr: (Math.random() - .5) * .01,
      c: COLORES[Math.floor(Math.random() * COLORES.length)], a: .12 + Math.random() * .22,
    };
  }

  function dibujar(o) {
    cx.save();
    cx.translate(o.x, o.y);
    cx.rotate(o.rot);
    cx.globalAlpha = o.a;
    cx.strokeStyle = o.c;
    cx.lineWidth = 3 * devicePixelRatio;
    cx.shadowColor = o.c;
    cx.shadowBlur = 18 * devicePixelRatio;
    const t = o.t;
    cx.beginPath();
    if (o.tipo === "nota") {                 // corchea: cabeza, plica y bandera
      cx.ellipse(-t / 6, t / 3, t / 5, t / 7, -0.4, 0, Math.PI * 2); cx.stroke();
      cx.beginPath(); cx.moveTo(t / 40, t / 3); cx.lineTo(t / 40, -t / 2); cx.quadraticCurveTo(t / 3, -t / 3, t / 3, 0); cx.stroke();
    } else if (o.tipo === "disco") {         // vinilo
      cx.arc(0, 0, t / 2, 0, Math.PI * 2); cx.stroke();
      cx.globalAlpha = o.a * .6; cx.beginPath(); cx.arc(0, 0, t / 3.2, 0, Math.PI * 2); cx.stroke();
      cx.globalAlpha = o.a * 1.4; cx.fillStyle = o.c; cx.beginPath(); cx.arc(0, 0, t / 9, 0, Math.PI * 2); cx.fill();
    } else if (o.tipo === "onda") {          // onda de sonido
      cx.moveTo(-t / 2, 0);
      for (let i = 1; i <= 24; i++) { const x = -t / 2 + t * i / 24; cx.lineTo(x, Math.sin(i / 24 * Math.PI * 4) * t / 4 * Math.sin(i / 24 * Math.PI)); }
      cx.stroke();
    } else if (o.tipo === "ecualizador") {   // barras
      const alto = [.5, .9, .65, 1, .4];
      alto.forEach((h, i) => { const x = -t / 2 + i * t / 5; cx.strokeRect(x, t / 2 - h * t, t / 7, h * t); });
    } else { cx.moveTo(0, -t / 2); cx.lineTo(t / 2, 0); cx.lineTo(0, t / 2); cx.lineTo(-t / 2, 0); cx.closePath(); cx.stroke(); }
    cx.restore();
  }

  function cuadro(ms) {
    cx.clearRect(0, 0, W, H);
    pulso *= .93;
    for (const s of estrellas) {
      cx.globalAlpha = .35 + .35 * Math.sin(ms / 700 + s.f);
      cx.fillStyle = "#fff";
      cx.beginPath(); cx.arc(s.x, s.y, s.r * devicePixelRatio, 0, 7); cx.fill();
    }
    for (const o of cosas) {
      o.y -= o.v * (1 + pulso * 4);
      o.rot += o.vr;
      if (o.y < -80) Object.assign(o, nueva());
      dibujar(o);
    }
    cx.globalAlpha = 1;
    requestAnimationFrame(cuadro);
  }

  medir();
  cosas = Array.from({ length: 26 }, () => nueva(Math.random() * H));
  addEventListener("resize", medir);
  requestAnimationFrame(cuadro);
  return { golpe() { pulso = 1; } };
})();

const Confeti = (() => {
  const cv = document.getElementById("confeti");
  const cx = cv.getContext("2d");
  let trozos = [], vivo = false;
  function lanzar(n = 160) {
    cv.width = innerWidth; cv.height = innerHeight;
    const col = ["#3ef2ff", "#ff4fd8", "#ffd23f", "#7dff5a", "#8b5cff", "#ffffff"];
    for (let i = 0; i < n; i++) {
      trozos.push({ x: innerWidth / 2 + (Math.random() - .5) * 200, y: innerHeight * .35, vx: (Math.random() - .5) * 18, vy: -Math.random() * 16 - 4,
        t: 7 + Math.random() * 9, r: Math.random() * 6, vr: (Math.random() - .5) * .4, c: col[i % col.length], vida: 160 + Math.random() * 80 });
    }
    if (!vivo) { vivo = true; requestAnimationFrame(paso); }
  }
  function paso() {
    cx.clearRect(0, 0, cv.width, cv.height);
    trozos = trozos.filter(p => p.vida-- > 0);
    for (const p of trozos) {
      p.vy += .45; p.vx *= .99; p.x += p.vx; p.y += p.vy; p.r += p.vr;
      cx.save(); cx.translate(p.x, p.y); cx.rotate(p.r); cx.fillStyle = p.c; cx.strokeStyle = "#0d0821"; cx.lineWidth = 2;
      cx.fillRect(-p.t / 2, -p.t / 2, p.t, p.t); cx.strokeRect(-p.t / 2, -p.t / 2, p.t, p.t); cx.restore();
    }
    if (trozos.length) requestAnimationFrame(paso); else { vivo = false; cx.clearRect(0, 0, cv.width, cv.height); }
  }
  return { lanzar };
})();
