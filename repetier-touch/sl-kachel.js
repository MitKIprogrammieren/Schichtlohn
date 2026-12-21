/* SchichtLohn-Kachel für Repetier Touch: Rolle je Kopf aus dem SL-Lager, letzter Druck, Rolle tauschen.
   Wird vom Installationsskript in app.html eingebunden. SL-Adresse setzt das Skript (SL_URL). */
(function () {
  "use strict";
  var SL = window.SL_URL || "http://192.168.1.30:8093";
  var DEMO = window.SL_DEMO || null;
  var daten = null, zuletzt = 0, laeuft = false;
  var N = function (v) { return Math.round(v).toLocaleString("de-DE"); };
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); };

  var css = document.createElement("style");
  css.textContent = [
    ".sl-kachel{grid-column:1/-1;display:flex;flex-direction:column;gap:8px;background:#2c2c2e;border:0;border-radius:16px;padding:10px 14px;color:#f5f5f7;font-family:inherit;box-sizing:border-box;min-height:110px}",
    ".sl-kachel .sl-kopf{font-size:12px;color:#30d158;letter-spacing:.3px;display:flex;justify-content:space-between}",
    ".sl-kachel .sl-zeile{display:flex;align-items:center;gap:14px}",
    ".sl-kachel .sl-rolle{width:48px;height:48px;border-radius:50%;border:8px solid #48484a;box-sizing:border-box;flex:none}",
    ".sl-kachel .sl-txt{flex:1;min-width:0}",
    ".sl-kachel .sl-name{font-size:17px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".sl-kachel .sl-info{font-size:13px;color:#8e8e93;margin-top:2px}",
    ".sl-kachel button,.sl-wahl button{background:#248a3d!important;background-image:none!important;color:#fff!important;font:inherit;font-weight:700!important;font-size:18px!important;border:0!important;border-radius:14px!important;box-shadow:none!important;text-shadow:none!important;padding:12px 18px;min-height:52px}",
    ".sl-wahl{position:fixed;inset:0;background:rgba(0,0,0,.94);z-index:9999;display:flex;flex-direction:column;padding:12px;box-sizing:border-box;color:#f5f5f7;font-family:inherit}",
    ".sl-wahl .sl-filter{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}",
    ".sl-wahl .sl-filter button{background:#3a3a3c!important;color:#f5f5f7!important;font-size:15px!important;padding:8px 12px;min-height:40px}",
    ".sl-wahl .sl-filter button.an{background:#248a3d!important;color:#fff!important}",
    ".sl-wahl .sl-liste{flex:1;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:6px;align-content:start}",
    ".sl-wahl .sl-sorte{display:flex;align-items:center;gap:10px;background:#2c2c2e;border-radius:8px;padding:10px;text-align:left;color:#f5f5f7;min-height:52px}",
    ".sl-wahl .sl-punkt{width:24px;height:24px;border-radius:50%;flex:none;border:2px solid #48484a}",
    ".sl-wahl .sl-oben{display:flex;justify-content:space-between;align-items:center;font-size:18px}"
  ].join("\n");
  document.head.appendChild(css);

  function holen(pfad, rumpf) {
    if (DEMO) return Promise.resolve(DEMO[pfad.split("?")[0]] || {ok: true});
    var o = rumpf ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(rumpf)} : {};
    return fetch(SL + pfad, o).then(function (r) {
      return r.json().then(function (d) { if (!r.ok) throw new Error((d && (d.fehler || d.error)) || ("Fehler " + r.status)); return d; });
    });
  }

  /* Welcher Drucker ist oben in der Touch-Oberfläche gewählt? Namen kommen vom Repetier-Server selbst. */
  var namen = [];
  fetch("/printer/list/").then(function (r) { return r.json(); }).then(function (d) {
    namen = ((d && d.data) || []).map(function (x) { return x.name; }).filter(Boolean).sort(function (a, b) { return b.length - a.length; });
  }).catch(function () {});
  var profil = "";
  function gewaehlt() {
    var oben = [].slice.call(document.querySelectorAll("h1,h2,header *,.title,.header *")).filter(function (e) {
      var r = e.getBoundingClientRect(); return r.top < 70 && r.height > 0 && !e.children.length;
    }).map(function (e) { return e.textContent.trim(); });
    for (var i = 0; i < namen.length; i++) if (oben.indexOf(namen[i]) >= 0) return namen[i];
    return "";
  }

  function laden() {
    if (laeuft) return;
    laeuft = true;
    profil = gewaehlt();
    holen("/api/repetier/kachel" + (profil ? "?profil=" + encodeURIComponent(profil) : "")).then(function (d) { daten = d; zuletzt = Date.now(); zeichnen(); })
      .catch(function () { daten = {ok: false, grund: "SchichtLohn nicht erreichbar"}; zeichnen(); })
      .then(function () { laeuft = false; });
  }

  function inhalt() {
    if (!daten) return '<div class="sl-kopf"><span>SchichtLohn · Lager</span></div><div class="sl-info">Lädt …</div>';
    if (!daten.ok) return '<div class="sl-kopf"><span>SchichtLohn · Lager</span></div><div class="sl-info">' + esc(daten.grund) + "</div>";
    var l = daten.letzter;
    var unten = l ? "letzter Druck: " + esc(l.titel) + " · " + String(l.gramm).replace(".", ",") + " g" + (l.kosten != null ? " · " + l.kosten.toFixed(2).replace(".", ",") + " €" : "") + (l.abgebrochen ? " · abgebrochen" : "") : "";
    return '<div class="sl-kopf"><span>SchichtLohn · Lager</span><span>' + esc(daten.drucker) + "</span></div>" +
      (daten.koepfe || []).map(function (k, i) {
        var leer = !k.sorte;
        return '<div class="sl-zeile"><span class="sl-rolle" style="background:' + esc(k.hex || "#2a2f35") + '"></span><div class="sl-txt">' +
          '<div class="sl-name">' + (leer ? esc(k.ort) + ": keine Rolle eingetragen" : esc(k.sorte)) + "</div>" +
          '<div class="sl-info">' + (leer ? "Antippen und Sorte aus dem Lager wählen" : esc(k.ort) + (k.g != null ? " · " + N(k.g) + " g auf der Rolle" : "")) + "</div>" +
          (i === 0 && unten ? '<div class="sl-info">' + unten + "</div>" : "") +
          '</div><button type="button" data-sl-ort="' + esc(k.ort) + '">' + (leer ? "Rolle wählen" : "Rolle tauschen") + "</button></div>";
      }).join("");
  }

  function zeichnen() {
    var k = document.querySelector(".sl-kachel");
    if (k) k.innerHTML = inhalt();
  }

  function einhaengen() {
    var liste = document.querySelector("rs-iconlist.home-grid div.iconlist");
    if (!liste || liste.querySelector(".sl-kachel")) return;
    var k = document.createElement("div");
    k.className = "sl-kachel";
    k.innerHTML = inhalt();
    liste.appendChild(k);
    if (Date.now() - zuletzt > 15000 || gewaehlt() !== profil) laden();
  }

  function wahl(ort) {
    holen("/api/repetier/sorten").then(function (d) {
      var sorten = d.sorten || [], filter = "";
      var mats = [];
      sorten.forEach(function (s) { var m = (s.material || "").split(/[ \-+]/)[0].toUpperCase(); if (m && mats.indexOf(m) < 0) mats.push(m); });
      var w = document.createElement("div");
      w.className = "sl-wahl";
      function bauen() {
        var gez = sorten.filter(function (s) { return !filter || (s.material || "").toUpperCase().indexOf(filter) === 0; });
        w.innerHTML = '<div class="sl-oben"><span>' + esc(ort) + ": welche Rolle steckt drin?</span><button type=\"button\" data-sl-zu>Schließen</button></div>" +
          '<div class="sl-filter"><button type="button" data-sl-f=""' + (filter ? "" : ' class="an"') + ">Alle</button>" +
          mats.map(function (m) { return '<button type="button" data-sl-f="' + esc(m) + '"' + (filter === m ? ' class="an"' : "") + ">" + esc(m) + "</button>"; }).join("") + "</div>" +
          '<div class="sl-liste">' + gez.map(function (s) {
            return '<button type="button" class="sl-sorte" data-sl-uid="' + esc(s.uid) + '"><span class="sl-punkt" style="background:' + esc(s.hex || "#888") + '"></span><span>' + esc(s.name) + "</span></button>";
          }).join("") + "</div>";
      }
      bauen();
      w.addEventListener("click", function (e) {
        var t = e.target.closest("button");
        if (!t) return;
        if (t.hasAttribute("data-sl-zu")) { w.remove(); return; }
        if (t.hasAttribute("data-sl-f")) { filter = t.getAttribute("data-sl-f"); bauen(); return; }
        var uid = t.getAttribute("data-sl-uid");
        if (!uid) return;
        t.disabled = true;
        holen("/api/drucker/fach", {drucker: daten && daten.drucker, ort: ort, uid: uid})
          .then(function () { w.remove(); zuletzt = 0; laden(); })
          .catch(function () { t.disabled = false; t.lastChild.textContent += " – Fehler"; });
      });
      document.body.appendChild(w);
    });
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-sl-ort]");
    if (b) { e.preventDefault(); e.stopPropagation(); wahl(b.getAttribute("data-sl-ort")); }
  }, true);
  /* Lange Namen in der linken Leiste (z. B. „Einstellungen“) so weit verkleinern, dass sie ganz hineinpassen */
  var passT = null;
  function passen() {
    var hs = document.querySelectorAll(".sidemenu h3");
    for (var i = 0; i < hs.length; i++) {
      var h = hs[i];
      if (h.getAttribute("data-sl-text") === h.textContent) continue;
      h.setAttribute("data-sl-text", h.textContent);
      h.style.whiteSpace = "nowrap"; h.style.overflow = "visible"; h.style.textOverflow = "clip";
      h.style.removeProperty("font-size");
      var basis = parseFloat(getComputedStyle(h).fontSize) || 14, gr = basis, platz = (h.parentElement || h).clientWidth - 2;
      while (h.scrollWidth > platz && gr > 9) { gr -= 0.5; h.style.setProperty("font-size", gr + "px", "important"); }
    }
  }
  new MutationObserver(function () { einhaengen(); clearTimeout(passT); passT = setTimeout(passen, 60); })
    .observe(document.documentElement, {childList: true, subtree: true, characterData: true});
  setInterval(function () { if (document.querySelector(".sl-kachel")) laden(); }, 30000);
  einhaengen();
})();
