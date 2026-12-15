/* After Sunset: behaviour for the one-page story.
 * Chapter bar, reveals, count-ups, lazy charts and the scrollytelling explainer.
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
      // A chart inside a closed box (a fold) waits until the box opens, so it is drawn at its real width.
      var box = node.closest ? node.closest("details:not([open])") : null;
      if (box) {
        box.addEventListener("toggle", function opened() {
          if (box.open) { box.removeEventListener("toggle", opened); draw(node); }
        });
        return;
      }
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

  function boot() {
    chapterBar();
    reveals();
    counters();
    charts();
    scrolly();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
