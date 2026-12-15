/* After Sunset: behaviour for the one-page story.
 * Chapter bar, reveals, count-ups, lazy charts, the scrollytelling explainer and the duck lab.
 * No dependencies besides Plotly, which the page already loads. Honours prefers-reduced-motion.
 */
(function () {
  "use strict";

  var root = document.documentElement;
  root.classList.add("js");
  var reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var hasIO = "IntersectionObserver" in window;

  function $(sel, ctx) { return (ctx || document).querySelector(sel); }
  function $$(sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); }
  function once(els, fn, options) {
    if (!hasIO) { els.forEach(fn); return; }
    var obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { fn(en.target); obs.unobserve(en.target); }
      });
    }, options);
    els.forEach(function (e) { obs.observe(e); });
  }

  // Monotone cubic through points: the same method as art.py (d3.curveMonotoneX), so no
  // peak or dip appears that is not in the data.
  function tangents(x, y) {
    var n = x.length, t = new Array(n), h = [], s = [], i;
    for (i = 0; i < n - 1; i++) { h.push(x[i + 1] - x[i]); s.push((y[i + 1] - y[i]) / h[i]); }
    for (i = 1; i < n - 1; i++) {
      var p = (s[i - 1] * h[i] + s[i] * h[i - 1]) / (h[i - 1] + h[i]);
      t[i] = (Math.sign(s[i - 1]) + Math.sign(s[i])) * Math.min(Math.abs(s[i - 1]), Math.abs(s[i]), 0.5 * Math.abs(p));
    }
    t[0] = (3 * s[0] - t[1]) / 2;
    t[n - 1] = (3 * s[n - 2] - t[n - 2]) / 2;
    return t;
  }
  function smoothPath(x, y) {
    var t = tangents(x, y), d = "M" + x[0].toFixed(1) + "," + y[0].toFixed(1);
    for (var i = 0; i < x.length - 1; i++) {
      var k = (x[i + 1] - x[i]) / 3;
      d += "C" + (x[i] + k).toFixed(1) + "," + (y[i] + k * t[i]).toFixed(1) + " " +
        (x[i + 1] - k).toFixed(1) + "," + (y[i + 1] - k * t[i + 1]).toFixed(1) + " " +
        x[i + 1].toFixed(1) + "," + y[i + 1].toFixed(1);
    }
    return d;
  }

  // ---------------------------------------------------------------- chapter bar
  function chapterBar() {
    var panels = $$("section.panel[data-nav]");
    if (panels.length < 2) return;
    var bar = document.createElement("nav");
    bar.className = "rail";
    bar.setAttribute("aria-label", "Chapters");
    var inner = document.createElement("div");
    inner.className = "rail-inner";
    var links = panels.map(function (p) {
      var a = document.createElement("a");
      a.href = "#" + p.id;
      a.textContent = p.getAttribute("data-nav");
      inner.appendChild(a);
      return a;
    });
    var prog = document.createElement("div");
    prog.className = "rail-progress";
    bar.appendChild(inner);
    bar.appendChild(prog);
    document.body.appendChild(bar);
    // Its height, for things that stick under it (the explainer's picture on phones).
    function railHeight() { root.style.setProperty("--rail-h", bar.offsetHeight + "px"); }
    railHeight();

    var ticking = false, last = -1;
    function update() {
      ticking = false;
      var vh = window.innerHeight, max = root.scrollHeight - vh;
      prog.style.transform = "scaleX(" + (max > 0 ? Math.min(1, window.scrollY / max) : 0).toFixed(4) + ")";
      bar.classList.toggle("show", panels[0].getBoundingClientRect().bottom < vh * 0.3);
      var active = 0;
      panels.forEach(function (p, i) {
        var r = p.getBoundingClientRect();
        if (r.top < vh * 0.45) active = i;
        if (!reduce && r.bottom > 0 && r.top < vh) {  // the sun sets as the chapter scrolls by (decoration)
          p.style.setProperty("--set", Math.min(1, Math.max(0, -r.top / r.height)).toFixed(3));
        }
      });
      if (active !== last) {
        links.forEach(function (a, i) {
          a.classList.toggle("active", i === active);
          if (i === active) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
        });
        var r = links[active].getBoundingClientRect(), ir = inner.getBoundingClientRect();
        if (r.left < ir.left || r.right > ir.right) inner.scrollLeft += r.left - ir.left - 16;
        last = active;
      }
    }
    window.addEventListener("scroll", function () {
      if (!ticking) { ticking = true; window.requestAnimationFrame(update); }
    }, { passive: true });
    window.addEventListener("resize", function () { railHeight(); update(); });
    update();
  }

  // ---------------------------------------------------------------- reveals and count-ups
  function reveals() {
    var els = $$(".reveal, section.panel");
    if (reduce || !hasIO) { els.forEach(function (e) { e.classList.add("in"); }); return; }
    once(els, function (e) { e.classList.add("in"); }, { rootMargin: "0px 0px -10% 0px", threshold: 0.1 });
  }

  function counters() {
    if (reduce) return;
    once($$("[data-count]"), function (el) {
      var target = parseFloat(el.getAttribute("data-count"));
      var dec = parseInt(el.getAttribute("data-decimals") || "0", 10);
      var pre = el.getAttribute("data-prefix") || "", suf = el.getAttribute("data-suffix") || "";
      var t0 = null;
      function step(t) {
        if (t0 === null) t0 = t;
        var p = Math.min(1, (t - t0) / 1300), e = 1 - Math.pow(1 - p, 3);
        el.textContent = pre + (target * e).toFixed(dec) + suf;
        if (p < 1) window.requestAnimationFrame(step);
      }
      window.requestAnimationFrame(step);
    }, { threshold: 0.6 });
  }

  // ---------------------------------------------------------------- charts, drawn when near the screen
  function charts() {
    function draw(node) {
      var spec = node.nextElementSibling;
      if (!spec) return;
      if (!window.Plotly) { window.setTimeout(function () { draw(node); }, 250); return; } // still loading
      var fig = JSON.parse(spec.textContent), L = fig.layout = fig.layout || {};
      var m = L.meta || {}, w = node.clientWidth || 600;
      if (m.aspect) {  // maps: height follows width, so a phone gets no empty band
        L.height = Math.min(m.maxHeight || 9999, Math.round(w * m.aspect + (m.extra || 0)));
      }
      if (m.narrow && w < (m.narrow.below || 560)) {  // phones: tighter margins, labels that fit
        if (m.narrow.annotations) L.annotations = m.narrow.annotations;
        setPaths(L, m.narrow.layout || {});
        (m.narrow.restyle || []).forEach(function (r) { setPaths(fig.data[r[0]], r[1]); });
      }
      if (L.height) node.style.minHeight = L.height + "px";
      // A swipe over a chart must scroll the page, so nothing zooms or pans; a tap shows values.
      L.dragmode = false;
      ["xaxis", "yaxis"].forEach(function (k) { L[k] = L[k] || {}; });
      Object.keys(L).forEach(function (k) { if (/^[xy]axis\d*$/.test(k)) L[k].fixedrange = true; });
      window.Plotly.newPlot(node, fig.data, L, {
        displayModeBar: false, responsive: true, scrollZoom: false, doubleClick: false, showTips: false
      });
    }
    function setPaths(obj, paths) {  // {"margin.l": 34} sets obj.margin.l
      Object.keys(paths).forEach(function (path) {
        var keys = path.split("."), o = obj;
        for (var i = 0; i < keys.length - 1; i++) { o[keys[i]] = o[keys[i]] || {}; o = o[keys[i]]; }
        o[keys[keys.length - 1]] = paths[path];
      });
    }
    once($$(".plotly-lazy"), draw, { rootMargin: "900px 0px" });
  }

  // ---------------------------------------------------------------- scrollytelling explainer
  function scrolly() {
    $$(".scrolly").forEach(function (sec) {
      var layers = $$(".ly", sec), steps = $$(".scrolly-step", sec), graphic = $(".scrolly-graphic", sec);
      var cur = 0, ticking = false;
      function set(n) {
        if (n === cur) return;
        cur = n;
        sec.setAttribute("data-step", n);
        layers.forEach(function (l) {
          var from = +(l.getAttribute("data-from") || 1), to = +(l.getAttribute("data-to") || 99);
          var dim = +(l.getAttribute("data-dim") || 99);
          l.classList.toggle("on", n >= from && n <= to);
          l.classList.toggle("dim", n >= dim);
        });
        steps.forEach(function (s) { s.classList.toggle("active", +s.getAttribute("data-step") === n); });
      }
      // A step starts when its top passes a line. Side by side (desktop), the line is just below
      // the middle of the screen. Stacked (phones), the picture stays at the top and the cards
      // pass beneath it, so the line sits in the space under the picture.
      function update() {
        ticking = false;
        var vh = window.innerHeight, line = 0.55 * vh;
        if (window.getComputedStyle(sec).display !== "grid") {
          var gb = graphic.getBoundingClientRect().bottom;
          line = gb + 0.4 * Math.max(0, vh - gb);
        }
        var n = 1;
        steps.forEach(function (s) { if (s.getBoundingClientRect().top <= line) n = +s.getAttribute("data-step"); });
        set(n);
      }
      sec.classList.add("live");
      update();
      window.addEventListener("scroll", function () {
        if (!ticking) { ticking = true; window.requestAnimationFrame(update); }
      }, { passive: true });
      window.addEventListener("resize", update);
    });
  }

  // ---------------------------------------------------------------- duck lab
  function lab() {
    var sec = $(".duck-lab");
    if (!sec) return;
    var data = JSON.parse($(".duck-lab-data", sec).textContent);
    var svg = $(".lab-svg", sec), NS = "http://www.w3.org/2000/svg";
    var W = 1000, H = 440, YW = H * 0.8, YT = H * 0.07, YMAX = 150;
    function X(h) { return h / 23 * W; }
    function Y(v) { return YW - v / YMAX * (YW - YT); }
    function el(tag, attrs, parent) {
      var e = document.createElementNS(NS, tag);
      Object.keys(attrs).forEach(function (k) { e.setAttribute(k, attrs[k]); });
      (parent || svg).appendChild(e);
      return e;
    }
    var defs = el("defs", {});
    defs.innerHTML =
      '<linearGradient id="lab-rf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d1f45"/><stop offset="1" stop-color="#0d1027"/></linearGradient>' +
      '<radialGradient id="lab-sd"><stop offset="0" stop-color="#fff7da"/><stop offset="0.55" stop-color="#fbd48a"/><stop offset="1" stop-color="#ec7455"/></radialGradient>' +
      '<radialGradient id="lab-sh"><stop offset="0" stop-color="#f5b04c" stop-opacity="0.8"/><stop offset="0.35" stop-color="#ec7455" stop-opacity="0.35"/><stop offset="1" stop-color="#ec7455" stop-opacity="0"/></radialGradient>' +
      '<filter id="lab-gl" x="-5%" y="-40%" width="110%" height="180%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>';
    var halo = el("circle", { r: 130, fill: "url(#lab-sh)" });
    var sun = el("circle", { r: 26, fill: "url(#lab-sd)" });
    var ridge = el("path", { fill: "url(#lab-rf)" });
    var ghost = el("path", { "class": "lab-ghost", fill: "none" });
    var rim = el("path", { "class": "lab-rim", fill: "none", filter: "url(#lab-gl)" });
    var faceG = el("g", { "class": "duck-face" });
    var beak = el("polygon", { fill: "#f5b04c" }, faceG);
    var eye = el("circle", { r: 7, fill: "#f7efe0" }, faceG);
    var pupil = el("circle", { r: 3.2, fill: "#11142a" }, faceG);
    [50, 100].forEach(function (v) {  // reference lines above the ridge, so they stay readable
      el("line", { x1: 0, x2: W, y1: Y(v), y2: Y(v), "class": "lab-grid" });
      el("text", { x: 6, y: Y(v) - 7, "class": "lab-axis" }).textContent = v + "% of average demand";
    });
    el("rect", { x: 0, y: YW, width: W, height: H - YW, fill: "#0b0e22" });
    el("line", { x1: 0, x2: W, y1: YW, y2: YW, "class": "lab-water" });
    ["midnight", "6am", "noon", "6pm"].forEach(function (lab, i) {
      el("text", { x: X(i * 6) + (i === 0 ? 4 : 0), y: YW + 28, "class": "lab-axis", "text-anchor": i === 0 ? "start" : "middle" }).textContent = lab;
    });

    var xs = [];
    for (var i = 0; i < 24; i++) xs.push(X(i));
    var num = $(".lab-num", sec), sub = $(".lab-sub", sec), out = $(".lab-year", sec);
    var range = $("input[type=range]", sec), play = $(".lab-play", sec);
    var buttons = $$("button[data-grid]", sec);
    var grid = "BR", yi = data.years.length - 1, cur = null, anim = null, timer = null;

    function stateFor(g, idx) {
      var st = data.grids[g].states, want = data.years[idx];
      for (var j = 0; j < st.length; j++) if (st[j].year === want) return st[j];
      return null;
    }
    function draw(v, sunH, ghostV) {
      var ys = v.map(Y), top = smoothPath(xs, ys);
      ridge.setAttribute("d", top + "L" + W + "," + YW + "L0," + YW + "Z");
      rim.setAttribute("d", top);
      ghost.setAttribute("d", ghostV ? smoothPath(xs, ghostV.map(Y)) : "");
      var f = sunH - Math.floor(sunH), a = Math.floor(sunH);
      var sy = ys[a] * (1 - f) + ys[Math.min(23, a + 1)] * f, sx = X(sunH);
      [sun, halo].forEach(function (c) { c.setAttribute("cx", sx.toFixed(1)); c.setAttribute("cy", sy.toFixed(1)); });
      sec.style.setProperty("--sun-x", (sunH / 23 * 100).toFixed(1) + "%");
      var hi = 16;
      for (var j = 17; j < 24; j++) if (v[j] > v[hi]) hi = j;
      var xp = xs[hi], yp = ys[hi], hw = W / 23, rh = YW - YT;
      beak.setAttribute("points", [
        [xp + 0.05 * hw, yp + 0.06 * rh], [xp + 0.95 * hw, yp + 0.105 * rh], [xp + 0.05 * hw, yp + 0.15 * rh]
      ].map(function (p) { return p[0].toFixed(1) + "," + p[1].toFixed(1); }).join(" "));
      eye.setAttribute("cx", (xp - 0.3 * hw).toFixed(1));
      eye.setAttribute("cy", (yp + 0.085 * rh).toFixed(1));
      pupil.setAttribute("cx", (xp - 0.3 * hw + 2.6).toFixed(1));
      pupil.setAttribute("cy", (yp + 0.085 * rh).toFixed(1));
    }
    function show(g, idx, instant) {
      var st = stateFor(g, idx);
      grid = g; yi = idx;
      out.textContent = data.years[idx];
      range.value = idx;
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-grid") === g ? "true" : "false"); });
      sec.classList.toggle("is-gap", !st);
      if (!st) {  // no reliable data for this grid and year: say so, never borrow another year's shape
        if (anim) { window.cancelAnimationFrame(anim); anim = null; }
        var first = data.grids[g].states[0];
        if (!cur) { draw(first.v, first.sun, null); cur = { v: first.v, sun: first.sun, gw: first.gw }; }
        ghost.setAttribute("d", smoothPath(xs, first.v.map(Y)));  // this grid's own 2023: real data
        num.textContent = "No data";
        sub.textContent = (data.grids[g].gaps || {})[data.years[idx]] || ("No data for " + data.grids[g].name + " in " + data.years[idx] + ".");
        return;
      }
      var base = data.grids[g].states[0];
      sub.textContent = "Evening climb +" + st.gw.toFixed(1) + " GW, " + st.pct + "% of average demand. " +
        data.grids[g].name + ", " + st.label.replace(/-/g, "\u2011") + ".";  // keep "Jan-Jun" on one line
      var from = cur || st, to = st, t0 = null, dur = (instant || reduce) ? 0 : 950;
      if (anim) window.cancelAnimationFrame(anim);
      function frame(t) {
        if (t0 === null) t0 = t;
        var p = dur ? Math.min(1, (t - t0) / dur) : 1;
        var e = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
        var v = from.v.map(function (a, j) { return a + (to.v[j] - a) * e; });
        var s = from.sun + (to.sun - from.sun) * e, gw = from.gw + (to.gw - from.gw) * e;
        draw(v, s, base.year !== to.year ? base.v : null);
        num.textContent = "+" + gw.toFixed(1) + " GW";
        cur = { v: v, sun: s, gw: gw };
        if (p < 1) anim = window.requestAnimationFrame(frame);
        else { cur = { v: to.v, sun: to.sun, gw: to.gw }; anim = null; }
      }
      anim = window.requestAnimationFrame(frame);
    }
    function stop() {
      if (timer) { window.clearInterval(timer); timer = null; }
      play.textContent = "Play";
      play.setAttribute("aria-pressed", "false");
    }
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        stop();
        // A new grid opens on the nearest year it has data for (later year on a tie), so the first
        // view is a shape, not a gap. The slider still reaches the gap years, which say why.
        var g = b.getAttribute("data-grid"), best = yi;
        if (!stateFor(g, yi)) {
          best = null;
          for (var d = 1; d < data.years.length && best === null; d++) {
            if (yi + d < data.years.length && stateFor(g, yi + d)) best = yi + d;
            else if (yi - d >= 0 && stateFor(g, yi - d)) best = yi - d;
          }
          if (best === null) best = yi;
        }
        show(g, best);
      });
    });
    range.addEventListener("input", function () { stop(); show(grid, +range.value); });
    play.addEventListener("click", function () {
      if (timer) { stop(); return; }
      play.textContent = "Pause";
      play.setAttribute("aria-pressed", "true");
      var next = yi >= data.years.length - 1 ? 0 : yi + 1;
      show(grid, next);
      timer = window.setInterval(function () {
        if (yi >= data.years.length - 1) { stop(); return; }
        show(grid, yi + 1);
      }, 1500);
    });
    show(grid, yi, true);
  }

  function boot() {
    chapterBar();
    reveals();
    counters();
    charts();
    scrolly();
    lab();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
