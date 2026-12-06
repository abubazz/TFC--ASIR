(function () {
  "use strict";
  var CFG = window.MATRIX_CONFIG || { apps: [] };

  /* ─── Lluvia digital ──────────────────────────────────────────────── */
  var cv = document.getElementById("rain"), ctx = cv.getContext("2d");
  var glyphs = "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン0123456789ZΞ<>*+=:".split("");
  var size = 26, cols, drops;
  function resize() {
    cv.width = window.innerWidth; cv.height = window.innerHeight;
    cols = Math.ceil(cv.width / size);
    drops = []; for (var i = 0; i < cols; i++) drops[i] = Math.random() * -50;
  }
  resize(); window.addEventListener("resize", resize);
  function rain() {
    ctx.fillStyle = "rgba(0,0,0,0.07)"; ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.font = size + "px monospace";
    for (var i = 0; i < cols; i++) {
      var y = drops[i] * size;
      ctx.fillStyle = "#d6ffe0";
      ctx.fillText(glyphs[(Math.random() * glyphs.length) | 0], i * size, y);
      ctx.fillStyle = "#00ff41";
      ctx.fillText(glyphs[(Math.random() * glyphs.length) | 0], i * size, y - size);
      if (y > cv.height && Math.random() > 0.975) drops[i] = 0;
      drops[i] += 1;
    }
  }
  setInterval(rain, 50); // ~20 fps: suficiente y ligero para el SoC de la TV

  /* ─── Reloj ───────────────────────────────────────────────────────── */
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function tick() {
    var d = new Date();
    document.getElementById("clock").textContent = pad(d.getHours()) + ":" + pad(d.getMinutes());
    document.getElementById("date").textContent = d.toLocaleDateString("es-ES",
      { weekday: "long", day: "numeric", month: "long" });
  }
  tick(); setInterval(tick, 1000);

  /* ─── Texto "Wake up, Neo" ────────────────────────────────────────── */
  var lines = ["Wake up, Neo...", "The Matrix has you...", "Follow the white rabbit.", "Knock, knock."];
  var li = 0, ci = 0, wake = document.getElementById("wake");
  function type() {
    var l = lines[li];
    if (ci <= l.length) { wake.textContent = l.slice(0, ci++); setTimeout(type, 90); }
    else { setTimeout(function () { ci = 0; li = (li + 1) % lines.length; type(); }, 2600); }
  }
  type();

  /* ─── Lanzar apps vía Luna (solo dentro de la TV) ─────────────────── */
  function launch(app) {
    if (window.PalmServiceBridge) {
      var b = new PalmServiceBridge();
      b.onservicecallback = function (msg) {
        var r = JSON.parse(msg);
        if (!r.returnValue) setStatus("> error: " + (r.errorText || app.id));
      };
      b.call("luna://com.webos.applicationManager/launch", JSON.stringify({ id: app.id }));
      setStatus("> ejecutando " + app.label.toLowerCase() + "...");
    } else {
      setStatus("> " + app.id + " (instala la app en la TV para poder abrir otras apps)");
    }
  }
  function setStatus(t) { document.getElementById("status").textContent = t; }

  /* ─── Rejilla navegable con el mando ──────────────────────────────── */
  var grid = document.getElementById("grid"), tiles = [], focus = 0, COLS = 5;
  CFG.apps.forEach(function (app, i) {
    var el = document.createElement("div");
    el.className = "tile"; el.textContent = app.label;
    el.addEventListener("click", function () { setFocus(i); launch(app); });
    el.addEventListener("mouseover", function () { setFocus(i); }); // puntero Magic Remote
    grid.appendChild(el); tiles.push(el);
  });
  function setFocus(i) {
    if (!tiles.length) return;
    focus = Math.max(0, Math.min(tiles.length - 1, i));
    tiles.forEach(function (t, j) { t.classList.toggle("focus", j === focus); });
  }
  setFocus(0);
  document.addEventListener("keydown", function (e) {
    switch (e.keyCode) {
      case 37: setFocus(focus - 1); break;
      case 39: setFocus(focus + 1); break;
      case 38: setFocus(focus - COLS); break;
      case 40: setFocus(focus + COLS); break;
      case 13: launch(CFG.apps[focus]); break;
      case 461: case 8: // ATRÁS
        if (window.webOS && webOS.platformBack) webOS.platformBack(); else window.close();
        break;
      default: return;
    }
    e.preventDefault();
  });

  /* ─── Estado de DeepWatch (opcional) ──────────────────────────────── */
  function poll() {
    if (!CFG.statusUrl) return;
    var x = new XMLHttpRequest();
    x.open("GET", CFG.statusUrl + "?t=" + Date.now());
    x.onload = function () {
      if (x.status === 200 && x.responseText) {
        var first = x.responseText.split("\n")[0].slice(0, 110);
        setStatus("> deepwatch: " + first);
      }
    };
    x.send();
  }
  poll(); setInterval(poll, 30000);
})();
