// Etikettwerk – Etiketten für Phomemo M110, M220 und M20 Pro (custom:etikettwerk-card).
// Wird in Home Assistant über einen kleinen Lader von jsDelivr geholt, siehe homeassistant/etikettwerk-loader.js.
function etikettwerkQuelle(){/*@@
<title>Etikettwerk</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&display=swap">
<!-- Der Server auf dem NUC hängt seinen alten Stil an das erste Stil-Element, deshalb steht hier ein abgeschaltetes. -->
<style media="not all"></style>
<!-- Gemeinsamer Stil aus dem Werke-Repo, Ordner gemeinsam/. Erneuern mit gemeinsam/etikettwerk_einsetzen.py -->
<style id="gw-stil">
:root{color-scheme:light;--grund:#f2f2f5;--karte:#fff;--feld:#f0f0f3;--linie:#ececf0;--tinte:#111114;--leise:#62626a;--akzent:#008537;--akzent-tinte:#fff;--warn:#b3261e;--schatten:0 8px 28px rgba(0,0,0,.12);
--schrift:-apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,"Segoe UI",Roboto,sans-serif}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--grund:#000;--karte:#1c1c1e;--feld:#2c2c2e;--linie:#2c2c2e;--tinte:#f5f5f7;--leise:#a1a1a8;--akzent:#30d158;--akzent-tinte:#04140a;--warn:#ff8a80;--schatten:none}}
:root[data-theme="dark"]{color-scheme:dark;--grund:#000;--karte:#1c1c1e;--feld:#2c2c2e;--linie:#2c2c2e;--tinte:#f5f5f7;--leise:#a1a1a8;--akzent:#30d158;--akzent-tinte:#04140a;--warn:#ff8a80;--schatten:none}
*{box-sizing:border-box}
[hidden]{display:none!important}
html,body{margin:0;height:100%}
body{background:var(--grund);color:var(--tinte);font:16px/1.35 var(--schrift);letter-spacing:-.011em;-webkit-text-size-adjust:100%;overflow:hidden;accent-color:var(--akzent)}
button,input,select{font:inherit;color:inherit;letter-spacing:inherit}
button{border:0;background:none;padding:0;cursor:pointer;-webkit-tap-highlight-color:transparent;touch-action:manipulation}
svg.i{fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;flex:none;display:block}
:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
::selection{background:color-mix(in srgb,var(--akzent) 30%,transparent)}
.app{height:100vh;height:100dvh;display:grid;grid-template-rows:auto minmax(clamp(170px,28vh,250px),1fr) auto minmax(0,auto) auto;grid-template-columns:minmax(0,1fr);padding:env(safe-area-inset-top) env(safe-area-inset-right) 0 env(safe-area-inset-left)}
.kopf{display:flex;align-items:center;justify-content:space-between;height:52px;padding:0 8px 0 18px;position:relative;z-index:5}
.kopf h1{margin:0;font-size:22px;font-weight:700;letter-spacing:-.022em}
.kopf h1 button{display:flex;align-items:center;gap:4px;min-height:44px;font-weight:inherit;letter-spacing:inherit}
.rund{width:44px;height:44px;border-radius:22px;display:grid;place-items:center;color:var(--akzent)}
.rund[aria-pressed="true"]{background:var(--akzent);color:var(--akzent-tinte)}
.werke{position:absolute;top:50px;left:12px;width:min(280px,calc(100vw - 24px));max-height:calc(100dvh - 70px);overflow:auto;background:var(--karte);border-radius:18px;box-shadow:0 12px 40px rgba(0,0,0,.28);padding:6px}
.werke a{display:flex;align-items:center;min-height:44px;padding:0 14px;border-radius:12px;color:inherit;text-decoration:none;font-weight:500}
.werke a[aria-current]{color:var(--akzent);font-weight:600}
.buehne{position:relative;min-height:0}
.buehne canvas{position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none}
.hinweis3d{position:absolute;inset:0;display:grid;place-items:center;text-align:center;padding:0 32px;font-size:15px;color:var(--leise)}
.masse{display:flex;justify-content:space-between;gap:12px;margin:0;padding:6px 18px 8px;font-size:15px;color:var(--leise);font-variant-numeric:tabular-nums}
.tafel{min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:0 12px;scrollbar-width:none;border-radius:22px}
.tafel::-webkit-scrollbar{display:none}
.karte{background:var(--karte);border-radius:22px;overflow:hidden}
.gruppe+.gruppe{border-top:1px solid var(--linie)}
.gruppe h2{margin:0;font-size:16px;font-weight:600}
.zu{width:100%;min-height:46px;display:flex;align-items:center;gap:8px;padding:0 14px 0 16px;text-align:left;font-weight:600}
.zu:focus-visible{outline-offset:-3px;border-radius:14px}
.zu em{margin-left:auto;font-style:normal;font-weight:400;font-size:15px;color:var(--leise);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
.zu em.warn{color:var(--warn);font-weight:500}
.zu svg{color:var(--leise);transition:transform .18s}
.zu[aria-expanded="true"]{color:var(--akzent)}
.zu[aria-expanded="true"] em{visibility:hidden}
.zu[aria-expanded="true"] svg{color:var(--akzent);transform:rotate(180deg)}
.innen{padding:0 12px 12px 16px}
.innen.lose{padding-top:14px}
.zeile{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:50px}
.zeile label{line-height:1.2}
.zeile label small{display:block;font-size:13.5px;color:var(--leise);margin-top:2px}
.zahl{display:flex;align-items:center;flex:none;width:178px;height:44px;background:var(--feld);border-radius:13px}
.zahl:focus-within{outline:2px solid var(--akzent)}
.zahl button{width:46px;height:44px;flex:none;display:grid;place-items:center;color:var(--akzent);-webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
.zahl button:disabled{opacity:.35}
.zahl input{flex:1 1 0;min-width:0;width:0;height:44px;border:0;background:none;outline:none;padding:0;text-align:right;font-size:17px;font-weight:600;font-variant-numeric:tabular-nums}
.zahl.ohne input{text-align:center}
.zahl i{font-style:normal;font-size:14px;color:var(--leise);padding:2px 5px 0 4px}
.grenze{margin:0 0 6px;font-size:14px;color:var(--warn);text-align:right}
.schieber{display:grid;grid-template-columns:1fr auto;gap:2px 12px;align-items:center;margin-top:12px;font-size:15px}
.schieber output{color:var(--leise);font-variant-numeric:tabular-nums}
.schieber input{grid-column:1/3;width:100%;height:32px;margin:0}
.wahl{display:flex;background:var(--feld);border-radius:13px;padding:3px;margin:0 0 8px -4px}
.wahl button{flex:1 1 auto;min-height:38px;padding:0 4px;border-radius:10px;font-size:14.5px;font-weight:500}
.wahl button[aria-pressed="true"]{background:var(--akzent);color:var(--akzent-tinte);font-weight:600}
.knopfreihe{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px -4px}
.knopfreihe button{flex:1 1 40%;min-height:42px;padding:0 10px;border-radius:13px;background:var(--feld);font-size:15px;font-weight:500}
.knopfreihe button[aria-pressed="true"]{background:var(--akzent);color:var(--akzent-tinte);font-weight:600}
.textfeld{display:block;margin:0 0 10px}
.textfeld span{display:block;font-size:14px;color:var(--leise);margin-bottom:4px}
.textfeld input{width:100%;height:44px;border:0;border-radius:13px;background:var(--feld);padding:0 14px;font-size:17px;font-weight:600}
.farben{display:flex;justify-content:space-between;margin:0 0 12px -6px}
.farben button{width:44px;height:44px;display:grid;place-items:center;border-radius:22px}
.farben button::before{content:"";width:28px;height:28px;border-radius:50%;background:var(--f);box-shadow:inset 0 0 0 1px rgba(128,128,128,.45)}
.farben button[aria-pressed="true"]{box-shadow:inset 0 0 0 2.5px var(--akzent)}
.klein{margin:6px 0 0;font-size:14px;line-height:1.4;color:var(--leise)}
.klein.fehler{color:var(--warn);font-weight:500}
.daten{margin:10px 0 0;font-size:15px}
.daten div{display:flex;justify-content:space-between;gap:12px;padding:5px 0}
.daten dt{color:var(--leise)}.daten dd{margin:0;font-variant-numeric:tabular-nums}
.speichern{padding:10px 12px calc(12px + env(safe-area-inset-bottom))}
.speichern .leiste{display:flex;gap:6px;padding:6px;background:var(--karte);border-radius:32px;box-shadow:var(--schatten)}
.speichern button{min-height:52px;border-radius:26px;font-size:17px;font-weight:600;color:var(--akzent);min-width:92px;padding:0 14px}
.speichern .haupt{flex:1;display:flex;align-items:center;justify-content:center;gap:9px;background:var(--akzent);color:var(--akzent-tinte)}
.speichern button:disabled{opacity:.45;cursor:default}
.meldung{margin:0;font-size:14.5px;text-align:center;color:var(--leise);padding:0 8px}
.meldung:not(:empty){padding-bottom:9px}
.meldung.fehler{color:var(--warn);font-weight:500}
.rueck{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:48px;margin:0 0 10px;padding:2px 4px 2px 18px;border-radius:16px;background:var(--tinte);color:var(--karte);font-size:15.5px}
.rueck span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.speichern .rueck button{flex:none;min-height:44px;min-width:0;border-radius:13px;font-size:15.5px;color:inherit;text-decoration:underline;text-underline-offset:3px}
@media (min-width:821px){
  .app{grid-template-columns:minmax(0,1fr) 400px;grid-template-rows:auto minmax(0,1fr) auto auto;grid-template-areas:"kopf tafel" "buehne tafel" "masse tafel" "masse speichern"}
  .kopf{grid-area:kopf;height:64px;padding-left:24px}.buehne{grid-area:buehne}
  .masse{grid-area:masse;align-self:end;justify-content:flex-start;gap:24px;padding:0 24px 24px}
  .tafel{grid-area:tafel;padding:14px 14px 0 0;border-radius:0}.speichern{grid-area:speichern;padding-left:0;padding-right:14px}
  #augeKnopf{display:none}
  .karte+.karte{margin-top:14px}
}
@media (max-width:820px){.app:not(.ansicht) .nur-ansicht,.app.ansicht .nur-werte{display:none}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
.laden{position:fixed;inset:0;display:grid;place-items:center;background:var(--grund);z-index:20;font-weight:600;color:var(--leise)}
.zeile .name small,.textfeld .name small{display:block;font-size:13.5px;font-weight:400;color:var(--leise);margin-top:2px}
label.zeile{cursor:pointer}
label.zeile select{max-width:62%;height:44px;border:0;border-radius:13px;background:var(--feld);padding:0 34px 0 14px;font-size:16px;font-weight:500;appearance:none;-webkit-appearance:none;text-overflow:ellipsis;
background-image:linear-gradient(45deg,transparent 50%,var(--akzent) 50%),linear-gradient(-45deg,transparent 50%,var(--akzent) 50%);background-size:6px 6px;background-position:right 19px center,right 13px center;background-repeat:no-repeat}
.schalter input{appearance:none;-webkit-appearance:none;flex:none;width:52px;height:32px;margin:0;border-radius:16px;background:color-mix(in srgb,var(--leise) 45%,var(--karte));position:relative;cursor:pointer;transition:background .18s}
.schalter input::before{content:"";position:absolute;left:3px;top:3px;width:26px;height:26px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:transform .18s}
.schalter input:checked{background:var(--akzent)}.schalter input:checked::before{transform:translateX(20px)}
label.zeile input[type=color]{width:64px;height:40px;padding:0;border:0;border-radius:13px;background:none;overflow:hidden;cursor:pointer;flex:none}
input[type=color]::-webkit-color-swatch-wrapper{padding:0}
input[type=color]::-webkit-color-swatch{border:1px solid color-mix(in srgb,var(--tinte) 25%,transparent);border-radius:13px}
.stapel{display:block;margin:0 0 10px}
.innen>.hinweis,.innen>.klein{display:block;margin:6px 0 8px;font-size:14px;line-height:1.4;color:var(--leise);font-weight:400}
.warnung{font-size:14.5px;line-height:1.4;color:var(--warn);background:color-mix(in srgb,var(--warn) 10%,var(--karte));border-radius:13px;padding:10px 14px;margin:0 0 8px}
.innen>.warnung{margin:6px 4px 10px -4px}
.aktionen{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 10px -4px}
.aktionen button,.mini{flex:1 1 auto;min-height:42px;padding:0 14px;border-radius:13px;background:var(--feld);font-size:15px;font-weight:500}
.aktionen .primaer{background:var(--akzent);color:var(--akzent-tinte);font-weight:600}
.aktionen .gefahr{color:var(--warn)}
.karte>*+*>.gruppe:first-child,.karte>*+.gruppe{border-top:1px solid var(--linie)}
.aktionen button.klein{margin:0;color:inherit;line-height:1.2}.aktionen button.gefahr{color:var(--warn)}
#eintraege{display:flex;flex-direction:column;gap:2px;margin:0 0 8px -8px}
.eintrag{display:flex;align-items:center;gap:12px;min-height:56px;padding:6px 10px;border-radius:14px;cursor:pointer}
.eintrag.aktiv{background:var(--feld)}
.eintrag.aktiv .info b{color:var(--akzent)}
.eintrag>svg{flex:none}
.eintrag .info{min-width:0;flex:1;font-size:14px;color:var(--leise);overflow:hidden;text-overflow:ellipsis}
.eintrag .info b{display:block;color:var(--tinte);font-size:16px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.eintrag .anz{font-size:14px;color:var(--leise)}
.tafel>.wahl{margin:0 0 10px;background:var(--karte)}
#warnungen:empty{display:none}
@media (min-width:821px){.tafel>.wahl{margin-bottom:14px}}
</style>
<style>
.app{grid-template-rows:auto minmax(170px,1fr) auto minmax(0,auto) auto}
.buehne{display:flex;align-items:center;justify-content:center;overflow:hidden}
.buehne #cv{position:static;inset:auto;width:auto;height:auto;flex:none;background:#fff;border-radius:6px;box-shadow:0 1px 2px rgba(0,0,0,.12),0 8px 26px rgba(0,0,0,.14);touch-action:none;cursor:crosshair}
.els{display:flex;flex-direction:column;gap:2px;margin:0 0 8px -8px}
.el,.sp{display:flex;gap:10px;align-items:center;width:100%;min-height:46px;border-radius:13px;padding:4px 12px;text-align:left}
.el[aria-pressed="true"],.sp[aria-pressed="true"]{background:var(--feld);font-weight:600}
.el .k{font-size:14px;color:var(--leise);width:66px;flex:none;font-weight:400}.el[aria-pressed="true"] .k{color:var(--akzent)}
.el .v,.sp .n{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.props{border-top:1px solid var(--linie);padding-top:8px}.props .row{display:block}.props .row:last-child{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0 -4px}
.btn{flex:1 1 auto;min-height:42px;padding:0 14px;border-radius:13px;background:var(--feld);font-size:15px;font-weight:500}.btn.danger{color:var(--warn)}
.textfeld textarea{width:100%;min-height:72px;border:0;border-radius:13px;background:var(--feld);color:var(--tinte);padding:11px 14px;font:600 17px/1.3 var(--schrift);resize:vertical}
.textfeld input[type=file]{height:auto;padding:12px 14px;font-size:15px;font-weight:400}
.note{font-size:14px;line-height:1.4;color:var(--leise)}.note b,.klein b{color:var(--tinte);font-weight:600}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px -4px}.chip{min-height:38px;padding:0 13px;border-radius:19px;background:var(--feld);font-size:14.5px;font-weight:500}
.chip[aria-pressed="true"]{background:var(--akzent);color:var(--akzent-tinte);font-weight:600}
.printers{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin:0 0 8px -4px}.pbtn{display:flex;flex-direction:column;gap:1px;padding:9px 13px;border-radius:13px;background:var(--feld);text-align:left;font-size:15px}.pbtn b{font-weight:600}.pbtn small{font-size:13px;color:var(--leise)}
.pbtn[aria-pressed="true"]{box-shadow:inset 0 0 0 2.5px var(--akzent)}.pbtn .aus{color:var(--warn)}
.logos{display:grid;grid-template-columns:repeat(auto-fill,minmax(68px,1fr));gap:8px;margin-left:-4px}.logo{position:relative;aspect-ratio:1;background:#fff;border-radius:13px;box-shadow:inset 0 0 0 1px var(--linie);padding:8px;cursor:pointer;display:grid;place-items:center}.logo img{max-width:100%;max-height:100%;object-fit:contain}
.logo .x{position:absolute;top:-4px;right:-4px;width:28px;height:28px;border-radius:50%;background:var(--karte);box-shadow:0 1px 4px rgba(0,0,0,.3);color:var(--warn);font-size:16px;line-height:1}
.logo.up{background:var(--feld);color:var(--akzent);font-size:13.5px;font-weight:500;text-align:center;line-height:1.25}.logo.up input{position:absolute;inset:0;opacity:0;cursor:pointer}
.suche{width:100%;height:44px;border:0;border-radius:13px;background:var(--feld);padding:0 14px;font-size:16px;color:var(--tinte);margin-bottom:8px}
.sllist{display:flex;flex-direction:column;gap:2px;max-height:280px;overflow-y:auto;margin:0 0 10px -8px}.sp .dot{width:18px;height:18px;border-radius:50%;flex:none;box-shadow:inset 0 0 0 1px rgba(128,128,128,.5)}.sp .c{font-size:14px;color:var(--leise);flex:none;font-weight:400}
.slmode{font-weight:600;color:var(--akzent)}
.masse #statusTxt{text-align:right}#status.on{color:var(--akzent)}
.msg{margin:0;font-size:14.5px;text-align:center;color:var(--leise);padding:0 8px}.msg:not(:empty){padding-bottom:9px}.msg.err,.msg.warn{color:var(--warn)}.msg.ok{color:var(--akzent)}
.bar{height:3px;border-radius:2px;margin:0 28px;overflow:hidden}.bar>i{display:block;height:100%;width:0;background:var(--akzent);transition:width .15s}
</style>
<style id="gw-modern">
.reiterband{display:none}
@media (min-width:821px){.gruppe.nur-handy{display:none}.gruppe.nur-handy+.gruppe{border-top:0}}
@media (max-width:820px){
:root{--buehne:#e6e8ea;--grund:#fff;--feld:#f1f2f4;--pille:#fff}
.app{--blatt:clamp(220px,38vh,318px);position:relative;background:var(--buehne);grid-template-rows:minmax(0,1fr) var(--blatt) auto}
.app:has(.tafel>.wahl,.bereiche>.wahl){--blatt:clamp(250px,43vh,390px)}
.app>*{grid-column:1}
.kopf{position:absolute;top:calc(8px + env(safe-area-inset-top));left:14px;right:14px;height:44px;padding:0}
.kopf h1{font-size:17px;font-weight:600;background:var(--pille);border-radius:22px;padding:0 12px 0 18px;min-height:44px;display:flex;align-items:center}
.kopf .rund:not([aria-pressed="true"]){background:var(--pille)}
.werke{left:0}
.app>.buehne{grid-row:1;margin:52px 0 40px}
.masse{grid-row:1;align-self:end;justify-content:center;gap:14px;padding:0 14px 14px;font-size:14px}
.tafel{grid-row:2;display:flex;flex-direction:column;overflow:hidden;padding:0;border-radius:28px 28px 0 0;background:var(--karte)}
.reiterband{display:flex;flex:none;gap:26px;overflow-x:auto;padding:8px 22px 0;border-bottom:1px solid var(--linie);scrollbar-width:none}
.reiterband::-webkit-scrollbar{display:none}
.reiterband button{flex:none;min-height:50px;font-size:16px;font-weight:500;color:var(--leise);box-shadow:none}
.reiterband button[aria-selected="true"]{color:var(--tinte);font-weight:600;box-shadow:inset 0 -3px var(--akzent)}
.reiterband button.warn{color:var(--warn)}
.reiterband button.warn::after{content:" !"}
.reiterband button:focus-visible{outline-offset:-4px;border-radius:12px}
.app.ansicht .reiterband{display:none}
.tafel>.karte{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;border-radius:0;scrollbar-width:none}
.tafel>.karte::-webkit-scrollbar{display:none}
.karte.mitreitern .gruppe{border:0}
.mitreitern .gruppe h2{display:none}
.tafel>.wahl,.bereiche>.wahl{flex:none;margin:12px 16px 0;background:var(--feld)}
.tafel>.wahl+.wahl{margin-top:8px}
.innen,.innen.lose{padding:12px 22px}
.zeile{min-height:60px}
.zahl{width:190px;height:48px;background:none}
.zahl button{width:46px;height:46px;border-radius:50%;background:var(--feld);color:var(--tinte)}
.zahl input{height:48px;text-align:center;font-size:22px;font-weight:600;letter-spacing:-.02em;border-radius:12px}
.zahl i{margin-left:-10px;padding:5px 8px 0 0}
.wahl,.knopfreihe,.farben,.aktionen,.segment,.formen,.kacheln{margin-left:0}
.wahl{border-radius:16px;padding:4px}
.wahl button{min-height:44px;border-radius:12px}
.wahl button[aria-pressed="true"],.app .wahl>div.an,.app .segment button.aktiv,.app .kachel.aktiv,.app .formKachel.aktiv,.knopfreihe button[aria-pressed="true"]{background:var(--tinte);color:var(--karte)}
.knopfreihe button{min-height:46px;border-radius:15px}
.textfeld input{height:48px;border-radius:15px}
.speichern{grid-row:3;position:relative;background:var(--karte);padding:8px 16px calc(14px + env(safe-area-inset-bottom))}
.speichern .leiste{gap:10px;padding:0;background:none;border-radius:0;box-shadow:none}
.speichern .leiste button{min-height:54px;border-radius:20px}
.speichern .leiste button:not(.haupt){background:var(--feld);color:var(--tinte)}
.rueck{position:absolute;left:16px;right:16px;bottom:100%;margin:0 0 4px}
}
@media (max-width:820px) and (prefers-color-scheme:dark){:root:not([data-theme="light"]){--buehne:#0b0c0d;--grund:#1a1b1d;--karte:#1a1b1d;--feld:#2a2b2e;--linie:#2f3033;--pille:#26272a}}
@media (max-width:820px){
.app{grid-template-rows:minmax(0,1fr) var(--blatt) auto}
.app>.buehne{margin:62px 18px 48px}
.chip[aria-pressed="true"]{background:var(--tinte);color:var(--karte)}
.chips,.printers,.logos,.els,.sllist{margin-left:0}
}
</style>
<main class="app">
<header class="kopf"><h1>Etikettwerk</h1></header>
<section class="buehne" aria-label="Vorschau"><canvas id="cv" width="320" height="240" aria-label="Etikettenvorschau"></canvas></section>
<p class="masse"><span id="ruler">40 × 30 mm</span><span id="status"><span id="statusTxt">Nicht verbunden</span></span></p>
<section class="tafel" aria-label="Einstellungen">
<div class="karte">
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gVorlage"><span>Vorlage</span><em id="kVorlage"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gVorlage" hidden>
<label class="zeile"><span class="name">Vorlage</span><select id="tpl">
<option value="box">Lagerbox / Regal</option>
<option value="adresse">Absender / Adresse</option>
<option value="vorrat">Vorrat mit Datum</option>
<option value="inventar">Gerät / Inventar mit QR</option>
<option value="preis">Preisschild</option>
<option value="ordner">Ordner / Akte</option>
<option value="kabel">Kabelfahne</option>
<option value="filament">Filament-Spule</option>
<optgroup label="Weihnachten">
<option value="geschenk">Geschenk-Anhänger (Für / Von)</option>
<option value="plaetzchen">Plätzchendose</option>
<option value="weihnachtsgruss">Frohe Weihnachten</option>
<option value="glueckauf">Glück auf! (Erzgebirge)</option>
</optgroup>
<option value="leer">Leer</option>
</select></label>
<div class="aktionen"><button type="button" id="saveDesign">Entwurf merken</button><button type="button" id="loadDesign">Entwurf laden</button></div>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gElemente"><span>Text, Codes und Bilder</span><em id="kElemente"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gElemente" hidden>
<div class="els" id="els"></div>
<div class="props" id="props"></div>
<p class="klein" style="margin:10px 0 6px">Neu hinzufügen</p>
<div class="add aktionen" style="margin-top:0"><button type="button" data-add="text">Text</button><button type="button" data-add="barcode">Barcode</button><button type="button" data-add="qr">QR-Code</button><button type="button" data-add="image">Bild</button><button type="button" data-add="line">Linie</button><button type="button" data-add="box">Rahmen</button></div>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gMotive"><span>Weihnachtsmotive</span><em id="kMotive"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gMotive" hidden>
<div id="motive"><div class="logos" data-gruppe="w"></div><p class="klein" style="margin:12px 0 6px">Erzgebirge</p><div class="logos" data-gruppe="e"></div></div>
<p class="klein">Antippen setzt das Motiv aufs Etikett. Ist gerade ein Motiv ausgewählt, wird es ausgetauscht.</p>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gLogos"><span>Logos</span><em id="kLogos"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gLogos" hidden>
<div class="logos" id="logos"></div>
<p class="klein">Antippen setzt das Logo aufs Etikett. Die Logos bleiben in diesem Browser gespeichert.</p>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gSl"><span>Spulen aus SchichtLohn</span><em id="kSl"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gSl" hidden>
<label class="textfeld" for="slUrl"><span class="name">Server</span><input id="slUrl" type="url" placeholder="https://schichtlohn.dein-tailnet.ts.net" autocomplete="off" spellcheck="false"></label>
<div class="aktionen"><button type="button" id="slLoad">Spulen laden</button></div>
<div id="slBody" hidden>
<input class="suche" id="slQ" type="search" placeholder="Suchen: PLA, Bambu, Schwarz" aria-label="Spulen durchsuchen">
<div class="sllist" id="slList"></div>
<div class="chips" id="slFmt"></div>
<label class="zeile schalter"><span class="name">Hochkant<small>um 90° gedreht auf derselben Rolle</small></span><input type="checkbox" id="slHoch"></label>
<div class="slslots" id="slSlots"></div>
<div class="aktionen"><button type="button" id="slLogos">Herstellerlogos übernehmen</button><button type="button" id="slFrei">Freies Etikett</button></div>
<p class="klein" id="slNote">Das Etikett ist dasselbe wie in SchichtLohn und auf der Waage. Der QR-Code öffnet die Rolle in SchichtLohn.</p>
</div>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gEtikett"><span>Größe und Material</span><em id="kEtikett"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gEtikett" hidden>
<div class="chips" id="sizes"></div>
<div class="zeile"><label for="lw">Breite</label><input type="number" id="lw" value="40" min="10" max="80" step="1"></div><div class="zeile"><label for="lh">Höhe</label><input type="number" id="lh" value="30" min="5" max="200" step="1"></div><label class="zeile"><span class="name">Material</span><select id="media"><option value="10">Etiketten mit Lücke</option><option value="11">Endlos</option><option value="38">Schwarzmarke</option></select></label><label class="zeile schalter"><span class="name">Quer drucken<small>um 90° drehen</small></span><input type="checkbox" id="rot"></label>
<p class="klein" id="meta"></p>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gDrucker"><span>Drucker</span><em id="kDrucker"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gDrucker" hidden>
<div class="wahl" id="weg"><button type="button" data-weg="ha" aria-pressed="false">Home Assistant</button><button type="button" data-weg="bt" aria-pressed="false">Bluetooth</button></div>
<div id="haBox"><div class="printers" id="haPrinters"></div><p class="klein" id="haNote">Suche die Druckbrücke in Home Assistant …</p></div>
<div id="btBox" hidden><div class="printers" id="printers"></div><div class="aktionen"><button type="button" class="primaer" id="connect">Verbinden</button><button type="button" id="disconnect">Trennen</button></div><p class="klein" id="btNote"></p></div>
</div>
</div>
<div class="gruppe">
<h2><button type="button" class="zu" aria-expanded="false" aria-controls="gDruck"><span>Druckeinstellungen</span><em id="kDruck"></em><svg class="i" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<div class="innen" id="gDruck" hidden>
<div class="zeile" data-einheit=""><label for="copies">Anzahl</label><input type="number" id="copies" value="1" min="1" max="99" step="1"></div><label class="zeile"><span class="name">Tempo</span><select id="speed"><option value="1">1 langsam</option><option value="2">2</option><option value="3" selected>3</option><option value="4">4</option><option value="5">5 schnell</option></select></label><div class="zeile" data-einheit=""><label for="dens">Schwärzung</label><input type="number" id="dens" value="10" min="1" max="15" step="1"></div><div class="zeile" data-einheit=""><label for="thr">Schwelle für Bilder</label><input type="number" id="thr" value="128" min="40" max="220" step="1"></div><label class="zeile schalter"><span class="name">Bilder rastern</span><input type="checkbox" id="dither" checked></label>
</div>
</div>
</div>
</section>
<div class="speichern">
<p class="msg" id="msg" role="status"></p>
<div class="leiste"><button type="button" class="haupt" id="print"><svg class="i" width="21" height="21" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 9V4h10v5M7 17H4v-7h16v7h-3M7 14h10v6H7z"/></svg>Drucken</button></div>
<div class="bar"><i id="prog"></i></div>
</div>
</main>
<span id="slStatus" hidden><span id="slStatusTxt">nicht geladen</span></span>
<script id="gw-bedienung">
// Gemeinsame Bedienung der Generatoren: Gruppen auf- und zuklappen, Zahlen eintippen, Werke wechseln.
// Zahlen: das ursprüngliche Feld (Regler oder Zahl) bleibt versteckt und hält Wert und Grenzen, davor steht das Feld mit Minus und Plus.
window.Bedienung = (() => {
  const zeichen = (d, g) => `<svg class="i" width="${g}" height="${g}" viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
  const PFEIL = 'm6 9 6 6 6-6';
  let felder = [], nr = 0, offen = null;
  const stellen = (s) => (String(s).split('.')[1] || '').length;
  const rund = (x) => Math.round(x * 100) / 100;
  const grenzen = (f) => { const lo = parseFloat(f.regler.min), hi = parseFloat(f.regler.max); return [Number.isNaN(lo) ? -Infinity : lo, Number.isNaN(hi) ? Infinity : hi]; };
  const komma = (x) => String(x).replace('.', ',').replace('-', '−');

  const plus = (f) => +f.regler.dataset.plus || 0;
  function text(f) {
    const v = parseFloat(f.regler.value);
    if (Number.isNaN(v)) return '';
    if (f.null && v === 0) return f.null;
    const w = v * f.mal + plus(f);
    return w.toFixed(Math.max(f.min, stellen(rund(w)))).replace('.', ',');
  }
  function zeige() {
    felder = felder.filter((f) => f.feld.isConnected);
    felder.forEach((f) => {
      if (document.activeElement !== f.feld || !f.tippt) f.feld.value = text(f);
      const v = parseFloat(f.regler.value), [lo, hi] = grenzen(f);
      const zu = f.regler.disabled;
      f.feld.disabled = zu; f.weg.disabled = zu || v <= lo; f.dazu.disabled = zu || v >= hi;
      if (f.einheit) f.einheit.hidden = !!(f.null && v === 0) || Number.isNaN(v);
    });
  }
  function setze(f, v) {
    f.regler.value = v === '' ? '' : rund(v);
    f.regler.dispatchEvent(new Event('input', { bubbles: true }));
    f.regler.dispatchEvent(new Event('change', { bubbles: true }));
    zeige();
  }
  function schritt(f, richtung) {
    f.grenze.hidden = true; f.tippt = false;
    const s = f.schritt, alt = parseFloat(f.regler.value), [lo, hi] = grenzen(f);
    if (Number.isNaN(alt)) { setze(f, f.start); return; }
    // auf den nächsten vollen Schritt, damit aus 52,3 mit Plus 52,5 wird
    const v = alt / s, neu = (richtung > 0 ? Math.floor(v + 1e-6) + 1 : Math.ceil(v - 1e-6) - 1) * s;
    setze(f, Math.min(hi, Math.max(lo, neu)));
  }
  function uebernehmen(f) {
    if (!f.tippt) return;
    f.tippt = false;
    const roh = f.feld.value.trim().replace(/\s|mm|%|°/g, '').replace(',', '.').replace('−', '-');
    if (roh === '' && f.leer) { f.grenze.hidden = true; setze(f, ''); return; }
    const v = f.null && /^(auto|ohne)/i.test(roh) ? 0 : (Number(roh) - plus(f)) / f.mal;
    const [lo, hi] = grenzen(f), falsch = roh === '' || !Number.isFinite(v);
    f.grenze.hidden = !(falsch || v < lo - 1e-9 || v > hi + 1e-9);
    if (!f.grenze.hidden) {
      const e = f.einheit ? ' ' + f.einheit.textContent : '';
      f.grenze.textContent = lo > -Infinity && hi < Infinity ? 'Möglich sind ' + komma(rund(lo * f.mal + plus(f))) + ' bis ' + komma(rund(hi * f.mal + plus(f))) + e + '.' : lo > -Infinity ? 'Möglich ist ab ' + komma(lo) + e + '.' : 'Bitte eine Zahl eintippen.';
    }
    if (falsch) { zeige(); return; }
    const merken = f.grenze.hidden ? '' : f.grenze.textContent;
    setze(f, Math.min(hi, Math.max(lo, v)));
    // Baut die Seite das Formular dabei neu auf, gehört der Hinweis ins neue Feld
    if (merken && !f.feld.isConnected) { const n = felder.find((x) => x.name === f.name); if (n) { n.grenze.textContent = merken; n.grenze.hidden = false; } }
  }
  // Knopf gedrückt halten zählt weiter
  let lauf = 0;
  const aus = () => { clearTimeout(lauf); lauf = 0; };
  ['pointerup', 'pointercancel', 'blur'].forEach((n) => window.addEventListener(n, aus, true));
  function halten(f, knopf, richtung) {
    let lief = false;
    knopf.addEventListener('pointerdown', (e) => {
      if (e.button) return;
      lief = false; let pause = 130;
      const tick = () => { const [lo, hi] = grenzen(f), v = parseFloat(f.regler.value); if (richtung > 0 ? v >= hi : v <= lo) return aus(); lief = true; pause = Math.max(45, pause * 0.94); schritt(f, richtung); lauf = setTimeout(tick, pause); };
      aus(); lauf = setTimeout(tick, 420);
    });
    knopf.addEventListener('pointerleave', () => { if (knopf.isConnected) aus(); });
    knopf.addEventListener('contextmenu', (e) => e.preventDefault());
    knopf.addEventListener('click', () => { if (lief) { lief = false; return; } schritt(f, richtung); });
  }
  // Zeile mit Zahl: o = { name, einheit, null, leer, start, mal }
  function zahl(z, regler, label, o) {
    const s = parseFloat(regler.step) || 1, id = 'w_' + (regler.id || 'z' + (++nr)), mal = o.mal || 1;
    const f = { regler, name: o.name, schritt: s, mal, min: Math.min(2, stellen(rund(s * mal))) || (o.einheit === 'mm' && s % 1 ? 1 : 0), null: o.null || '', leer: !!o.leer, start: o.start || 0, tippt: false };
    if (o.einheit === 'mm') regler.step = '0.01'; else if (regler.type === 'number') regler.step = 'any';
    regler.hidden = true;
    const k = document.createElement('div');
    k.className = 'zahl' + (o.einheit ? '' : ' ohne');
    k.innerHTML = `<button type="button">${zeichen('M5 12h14', 20)}</button><input type="text" id="${id}" inputmode="decimal" enterkeyhint="done" autocomplete="off">${o.einheit ? `<i>${o.einheit}</i>` : ''}<button type="button">${zeichen('M5 12h14M12 5v14', 20)}</button>`;
    z.append(k); label.htmlFor = id;
    [f.weg, f.dazu] = k.querySelectorAll('button'); f.feld = k.querySelector('input'); f.einheit = k.querySelector('i');
    f.weg.setAttribute('aria-label', o.name + ': weniger'); f.dazu.setAttribute('aria-label', o.name + ': mehr');
    if (o.leer) f.feld.placeholder = o.leer;
    f.grenze = document.createElement('p'); f.grenze.className = 'grenze'; f.grenze.hidden = true; f.grenze.setAttribute('role', 'alert'); z.after(f.grenze);
    halten(f, f.weg, -1); halten(f, f.dazu, 1);
    f.feld.addEventListener('focus', () => f.feld.select());
    f.feld.addEventListener('input', () => { f.tippt = true; });
    f.feld.addEventListener('blur', () => uebernehmen(f));
    f.feld.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); uebernehmen(f); f.feld.blur(); }
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); uebernehmen(f); schritt(f, e.key === 'ArrowUp' ? 1 : -1); }
    });
    felder.push(f);
  }
  function zahlenfelder() {
    document.querySelectorAll('.zeile').forEach((z) => {
      const regler = z.querySelector('input[type=range],input[type=number]'), label = z.querySelector('label');
      if (!regler) return;
      zahl(z, regler, label, { name: label.firstChild.textContent.trim(), leer: regler.placeholder, einheit: z.dataset.einheit === undefined ? 'mm' : z.dataset.einheit, null: z.dataset.null, mal: +z.dataset.mal || 1 });
    });
  }

  // ---------- Formulare, die das Werk selbst aufbaut (Gridwerk, Lichtwerk, Backwerk) ----------
  // Überschriften (h3) werden zu Gruppen, Beschriftungen mit Feld zu Zeilen. data-kurz am h3 ist der Kurzwert rechts.
  function beschriften(label, roh) {
    let name = roh.trim(), klein = '', einheit = '';
    const e = name.match(/\s*(?:\((mm|%|°)\)|\s(mm|%|°))$/);
    if (e) { einheit = e[1] || e[2]; name = name.slice(0, e.index).trim(); }
    const k = name.match(/^(.*?)\s*\((.+)\)$/);
    if (k) { name = k[1]; klein = k[2]; }
    const t = document.createElement('span'); t.className = 'name'; t.textContent = name;
    if (klein) { const s = document.createElement('small'); s.textContent = klein; t.append(s); }
    return { t, name, einheit };
  }
  function feld(label) {
    const ein = label.querySelector('input,select,textarea');
    if (!ein || label.classList.contains('fertig')) { label.classList.add('stapel'); return; }
    label.classList.add('fertig');
    if (ein.type === 'checkbox') { label.classList.add('zeile', 'schalter'); const t = beschriften(label, label.textContent).t; label.replaceChildren(t, ein); return; }
    const b = beschriften(label, [...label.childNodes].filter((n) => n !== ein).map((n) => n.textContent).join(''));
    if (ein.type === 'number' || ein.type === 'range') {
      const z = document.createElement('div'); z.className = 'zeile';
      const l = document.createElement('label'); l.append(b.t);
      label.replaceWith(z); z.append(l, ein);
      zahl(z, ein, l, { name: b.name, einheit: ein.dataset.einheit === undefined ? b.einheit : ein.dataset.einheit, null: ein.dataset.null, leer: ein.placeholder, start: +ein.dataset.start || 0, mal: +ein.dataset.mal || 1 });
    } else {
      label.classList.add(ein.type === 'color' || ein.tagName === 'SELECT' ? 'zeile' : 'textfeld');
      label.replaceChildren(b.t, ein);
    }
  }
  function gruppeBauen(titel, kurz, warn) {
    const g = document.createElement('div'), an = titel === offen, id = 'd' + (++nr);
    g.className = 'gruppe';
    g.innerHTML = `<h2><button type="button" class="zu" aria-expanded="${an}" aria-controls="${id}"><span></span><em></em>${zeichen(PFEIL, 19)}</button></h2><div class="innen" id="${id}"></div>`;
    const b = g.querySelector('.zu'); b.dataset.gruppe = titel; b.children[0].textContent = titel; b.children[1].textContent = kurz || ''; b.children[1].classList.toggle('warn', !!warn);
    const i = g.lastChild; i.hidden = !an;
    return [g, i];
  }
  function aufruesten(kasten) {
    const kinder = [...kasten.children];
    if (!kinder.length || kinder[0].classList.contains('gruppe')) return;
    const raus = []; let innen = null;
    kinder.forEach((k) => {
      if (k.tagName === 'H3' || !innen) {
        const h3 = k.tagName === 'H3', [g, i] = gruppeBauen(h3 ? k.firstChild.textContent : kasten.dataset.titel || 'Einstellungen', h3 ? k.dataset.kurz : kasten.dataset.kurz, h3 && k.dataset.warn);
        raus.push(g); innen = i;
        if (h3) { [...k.children].forEach((c) => { c.classList.add('klein'); i.append(c); }); return; }
      }
      innen.append(k);
    });
    kasten.replaceChildren(...raus);
    kasten.querySelectorAll('label').forEach(feld);
    zeige();
  }

  // Erst den gedrückten Knopf zeigen, dann rechnen: nachMalen startet die Arbeit nach dem nächsten Bild, erledigen holt sie sofort nach
  let arbeit = null;
  function erledigen() { const f = arbeit; arbeit = null; if (f) f(); }
  function nachMalen(f) {
    arbeit = f;
    const los = () => { if (arbeit === f) erledigen(); };
    requestAnimationFrame(() => setTimeout(los, 0)); setTimeout(los, 250);
  }

  let neuZeichnen = null;
  function klappen(b) {
    const auf = b.getAttribute('aria-expanded') !== 'true', titel = b.dataset.gruppe || b.getAttribute('aria-controls'), oben = b.getBoundingClientRect().top;
    offen = auf ? titel : null;
    if (neuZeichnen) neuZeichnen();
    let ziel = null;
    document.querySelectorAll('.zu').forEach((x) => {
      const an = (x.dataset.gruppe || x.getAttribute('aria-controls')) === offen;
      x.setAttribute('aria-expanded', String(an)); document.getElementById(x.getAttribute('aria-controls')).hidden = !an;
      if ((x.dataset.gruppe || x.getAttribute('aria-controls')) === titel) ziel = x;
    });
    if (!ziel) return;
    if (auf) ziel.closest('.gruppe').scrollIntoView({ block: 'nearest' });
    if (!ziel.contains(document.activeElement)) ziel.focus({ preventScroll: true });
  }
  document.addEventListener('click', (e) => { const b = e.target.closest && e.target.closest('.zu'); if (b) klappen(b); });

  // Kamera beim Ändern der Bühne mitziehen: Modell bleibt ganz im Bild, die Drehung bleibt
  function mitziehen(kamera, ziel, aspekt) {
    const v = kamera.fov * Math.PI / 180, eng = (a) => Math.sin(Math.min(v, 2 * Math.atan(Math.tan(v / 2) * a)) / 2);
    kamera.position.sub(ziel).multiplyScalar(eng(kamera.aspect) / eng(aspekt)).add(ziel);
    kamera.aspect = aspekt; kamera.updateProjectionMatrix();
  }

  // Andere Werke: Auswahl am Namen. Auf der Werke-Startseite wechselt sie den Reiter, sonst direkt die Seite.
  const WERKE = [['Gridwerk', 8099], ['Etikettwerk', 8096], ['Lichtwerk', 8100], ['Backwerk', 8106], ['Flechtwerk', 8142], ['Kistenwerk', 8143], ['Stapelwerk', 8147], ['Sternwerk', 8144], ['Schnitzwerk', 8145], ['Lithowerk', 8137], ['Konturwerk', 8089], ['Tracefinity', 8087]];
  function wechsler() {
    const h = document.querySelector('.kopf h1'), name = h.textContent.trim();
    if (window.claude) return;
    const wirt = 'http://' + location.hostname + ':', imRahmen = window.self !== window.top;
    const ziel = (w) => imRahmen ? wirt + '8090/#g=Generatorwerk&w=' + w[0] : wirt + w[1] + '/';
    h.innerHTML = `<button type="button" aria-expanded="false" aria-controls="werkeListe">${name}${zeichen(PFEIL, 20)}</button>`;
    const n = document.createElement('nav'); n.className = 'werke'; n.id = 'werkeListe'; n.hidden = true; n.setAttribute('aria-label', 'Andere Werke');
    n.innerHTML = WERKE.map((w) => `<a target="_top" href="${ziel(w)}"${w[0] === name ? ' aria-current="page"' : ''}>${w[0]}</a>`).join('') + `<a target="_top" href="${wirt}8090/#">Alle Werke</a>`;
    h.after(n);
    const b = h.firstChild, stelle = (an) => { n.hidden = !an; b.setAttribute('aria-expanded', String(an)); };
    b.addEventListener('click', (e) => { e.stopPropagation(); stelle(n.hidden); });
    n.addEventListener('click', () => stelle(false));
    document.addEventListener('pointerdown', (e) => { if (!n.contains(e.target) && !b.contains(e.target)) stelle(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !n.hidden) { stelle(false); b.focus(); } });
  }
  function auge() {
    const k = document.getElementById('augeKnopf'), app = document.querySelector('.app');
    if (k) k.addEventListener('click', () => { const an = app.classList.toggle('ansicht'); k.setAttribute('aria-pressed', String(an)); document.querySelector('.tafel').scrollTop = 0; });
  }
  // Rückgängig: Streifen über „Speichern“ nach Löschen oder Vorlage, verschwindet von selbst
  let streifen = null, streifenZeit = 0;
  function rueckWeg() { clearTimeout(streifenZeit); if (streifen) streifen.hidden = true; }
  function rueckgaengig(meldung, zurueck) {
    if (!streifen) {
      streifen = document.createElement('div'); streifen.className = 'rueck';
      streifen.innerHTML = '<span role="status"></span><button type="button">Rückgängig</button>';
      document.querySelector('.speichern').prepend(streifen);
    }
    clearTimeout(streifenZeit); streifen.hidden = false;
    streifen.firstChild.textContent = meldung;
    streifen.lastChild.onclick = () => { rueckWeg(); zurueck(); };
    streifenZeit = setTimeout(rueckWeg, 10000);
  }
  zahlenfelder(); wechsler(); auge();
  return {
    zeige, aufruesten, rueckgaengig, rueckWeg, mitziehen, nachMalen, erledigen,
    felder: (kasten) => { kasten.querySelectorAll('label').forEach(feld); zeige(); },
    beimKlappen: (f) => { neuZeichnen = f; },
    oeffne: (titel) => { offen = titel; },
    wert: (id, inhalt, warnung) => { const e = document.getElementById(id); e.textContent = inhalt; e.classList.toggle('warn', !!warnung); },
  };
})();

</script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/jsbarcode/3.11.6/JsBarcode.all.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcode-generator/1.4.4/qrcode.min.js"></script>
<script>
const PRINTERS={
  m110:{name:"M110",dpi:203,head:384,maxW:50,sprache:"escpos",info:"203 dpi · 48 mm Kopf"},
  m220:{name:"M220",dpi:203,head:576,maxW:75,sprache:"escpos",info:"203 dpi · 20–75 mm"},
  m20p:{name:"M20 Pro",dpi:300,head:576,maxW:50,sprache:"tspl",info:"300 dpi · 20–50 mm"}
};
const SIZES=[[40,30],[50,30],[30,20],[50,25],[40,20],[25,15],[50,50],[50,80],[60,40],[70,50],[75,50]];
const S={printer:"m110",w:40,h:30,media:10,rot:false,els:[],sel:0};
const $=id=>document.getElementById(id);
let uid=1;
const imgCache=new Map();
// Beispiel-QR für die Filament-Vorlage: Rolle in SchichtLohn (eingetragene Adresse, sonst Platzhalter)
function slBeispielQr(){let b="";try{b=slBase();}catch(e){}return (b||"https://schichtlohn.local")+"/app/?rolle=42";}
function tpl(name){
  const W=S.w,H=S.h;
  // Kopfzeile (kopf:true) ist der Platz fürs Herstellerlogo: Logo antippen ersetzt sie
  if(name==="filament")return[
    {t:"text",x:2,y:1.8,w:W-4,size:3.4,bold:true,align:"left",text:"Bambu Lab",kopf:true},
    {t:"text",x:2,y:7,w:W-4,size:5.2,bold:true,align:"left",text:"PLA Basic"},
    {t:"text",x:2,y:13,w:W-4,size:3.5,bold:false,align:"left",text:"Schwarz"},
    {t:"text",x:2,y:17,w:W-4,size:2.7,bold:false,align:"left",text:"1,75 mm · 220 °C · 1 kg"},
    {t:"line",x:2,y:20.7,w:W-4,h:0,stroke:0.25},
    {t:"barcode",x:2,y:H-8.2,w:W-14,h:6.4,data:"4006381333931",text:false},
    {t:"qr",x:W-9.6,y:H-9.1,w:7.6,data:slBeispielQr()}];
  if(name==="box")return[
    {t:"box",x:1,y:1,w:W-2,h:H-2,stroke:0.5},
    {t:"text",x:3,y:3,w:W-6,size:3,bold:false,align:"left",text:"Regal B · Fach 3"},
    {t:"text",x:3,y:8,w:W-6,size:7,bold:true,align:"left",text:"M3 Schrauben"},
    {t:"line",x:3,y:17,w:W-6,h:0,stroke:0.4},
    {t:"text",x:3,y:19,w:W-6,size:3.2,bold:false,align:"left",text:"DIN 912 · 8–20 mm"}];
  const heute=new Date().toLocaleDateString("de-DE");
  if(name==="adresse")return[
    {t:"text",x:2,y:2,w:W-4,size:3,bold:false,align:"left",text:"Absender"},
    {t:"text",x:2,y:6.5,w:W-4,size:4.2,bold:true,align:"left",text:"Max Mustermann"},
    {t:"text",x:2,y:12,w:W-4,size:3.6,bold:false,align:"left",text:"Musterstraße 12\n10115 Berlin"}];
  if(name==="vorrat")return[
    {t:"text",x:2,y:2,w:W-4,size:6,bold:true,align:"left",text:"Tomatensoße"},
    {t:"text",x:2,y:10,w:W-4,size:3.4,bold:false,align:"left",text:"Eingefroren: "+heute},
    {t:"text",x:2,y:15,w:W-4,size:3.4,bold:false,align:"left",text:"Haltbar bis: 3 Monate"},
    {t:"line",x:2,y:H-6,w:W-4,h:0,stroke:0.3},
    {t:"text",x:2,y:H-5,w:W-4,size:3,bold:false,align:"right",text:"2 Portionen"}];
  if(name==="inventar")return[
    {t:"text",x:2,y:2,w:W-16,size:3,bold:false,align:"left",text:"Eigentum von"},
    {t:"text",x:2,y:6,w:W-16,size:4.5,bold:true,align:"left",text:"Werkstatt"},
    {t:"text",x:2,y:12,w:W-16,size:3.2,bold:false,align:"left",text:"Akkuschrauber\nInv.-Nr. 0042"},
    {t:"qr",x:W-13,y:2,w:11,data:"https://example.com/inventar/0042"},
    {t:"barcode",x:2,y:H-8,w:W-4,h:6,data:"INV0042",text:false}];
  if(name==="preis")return[
    {t:"text",x:2,y:2,w:W-4,size:3.6,bold:false,align:"center",text:"Bambu-Halter, PETG"},
    {t:"text",x:2,y:7.5,w:W-4,size:10,bold:true,align:"center",text:"4,90 €"},
    {t:"barcode",x:6,y:H-8,w:W-12,h:6,data:"ART-1001",text:false}];
  if(name==="ordner")return[
    {t:"text",x:1,y:2,w:W-2,size:4,bold:false,align:"center",text:"2026"},
    {t:"line",x:3,y:8,w:W-6,h:0,stroke:0.4},
    {t:"text",x:1,y:10,w:W-2,size:7,bold:true,align:"center",text:"Rechnungen"},
    {t:"text",x:1,y:H-6,w:W-2,size:3.2,bold:false,align:"center",text:"Jan – Dez"}];
  // Weihnachten: Motiv links, Schrift rechts daneben
  const mg=Math.min(H-6,W*0.36),mx=mg+4.5,mw=W-mx-2.5;
  if(name==="geschenk")return[
    {t:"box",x:1,y:1,w:W-2,h:H-2,stroke:0.4},
    motivEl("geschenk",2.5,(H-mg)/2,mg),
    {t:"text",x:mx,y:H*0.13,w:mw,size:H*0.1,bold:false,align:"left",text:"Für"},
    {t:"text",x:mx,y:H*0.24,w:mw,size:H*0.18,bold:true,align:"left",text:"Name"},
    {t:"line",x:mx,y:H*0.5,w:mw,h:0,stroke:0.3},
    {t:"text",x:mx,y:H*0.56,w:mw,size:H*0.1,bold:false,align:"left",text:"Von"},
    {t:"text",x:mx,y:H*0.67,w:mw,size:H*0.18,bold:true,align:"left",text:"Name"}];
  if(name==="plaetzchen")return[
    motivEl("lebkuchen",2,(H-mg)/2,mg),
    {t:"text",x:mx,y:H*0.16,w:mw,size:H*0.17,bold:true,align:"left",text:"Plätzchen"},
    {t:"text",x:mx,y:H*0.4,w:mw,size:H*0.12,bold:false,align:"left",text:"Vanillekipferl"},
    {t:"line",x:mx,y:H*0.6,w:mw,h:0,stroke:0.3},
    {t:"text",x:mx,y:H*0.67,w:mw,size:H*0.1,bold:false,align:"left",text:"Gebacken: "+heute}];
  if(name==="weihnachtsgruss"){const g=H*0.42;return[
    motivEl("flocke",W*0.06,H*0.15,g*0.62),
    motivEl("tanne",(W-g)/2,H*0.05,g),
    motivEl("flocke",W*0.94-g*0.62,H*0.15,g*0.62),
    {t:"text",x:1.5,y:H*0.52,w:W-3,size:H*0.19,bold:true,align:"center",text:"Frohe Weihnachten"},
    {t:"text",x:1.5,y:H*0.78,w:W-3,size:H*0.11,bold:false,align:"center",text:"und einen guten Rutsch"}];}
  if(name==="glueckauf"){const g=H*0.5;return[
    motivEl("schwibbogen",(W-g)/2,H*0.03,g),
    {t:"text",x:1.5,y:H*0.55,w:W-3,size:H*0.2,bold:true,align:"center",text:"Glück auf!"},
    {t:"text",x:1.5,y:H*0.8,w:W-3,size:H*0.11,bold:false,align:"center",text:"Frohe Weihnachten"}];}
  if(name==="kabel")return[
    {t:"text",x:1,y:2,w:W-2,size:4.5,bold:true,align:"center",text:"NAS DsCLoud"},
    {t:"line",x:2,y:H/2,w:W-4,h:0,stroke:0.3},
    {t:"text",x:1,y:H/2+2,w:W-2,size:4.5,bold:true,align:"center",text:"NAS DsCLoud"}];
  return[];
}
function setEls(a){
  // Aufräumen: übereinanderliegende Logos (gleiche Stelle) aus der alten Fassung – das zuletzt eingefügte bleibt
  const ort=e=>e.t==="image"?e.x+"|"+e.y:null,letzte=new Map();a.forEach((e,i)=>{const k=ort(e);if(k)letzte.set(k,i);});
  S.els=a.filter((e,i)=>{const k=ort(e);return !k||letzte.get(k)===i;}).map(e=>({...e,id:uid++}));S.sel=S.els[0]?.id||0;}
function px(){return PRINTERS[S.printer].dpi/25.4;}
function dims(){const k=px();return{w:Math.round(S.w*k),h:Math.round(S.h*k)};}
function drawLabel(ctx,k,forPrint){
  const W=S.w*k,H=S.h*k;
  ctx.fillStyle="#fff";ctx.fillRect(0,0,W,H);
  ctx.fillStyle="#000";ctx.strokeStyle="#000";ctx.textBaseline="top";
  for(const e of S.els){
    if(e.t==="text"){
      ctx.font=`${e.bold?600:400} ${e.size*k}px "IBM Plex Sans", Arial, sans-serif`;
      ctx.textAlign=e.align;
      const ax=e.align==="left"?e.x:e.align==="center"?e.x+e.w/2:e.x+e.w;
      String(e.text).split("\n").forEach((ln,i)=>ctx.fillText(ln,ax*k,(e.y+i*e.size*1.15)*k,e.w*k));
    }else if(e.t==="barcode"){
      try{const c=document.createElement("canvas");
        JsBarcode(c,e.data||"0",{format:"CODE128",displayValue:!!e.text,margin:0,height:100,width:2,fontSize:28});
        ctx.imageSmoothingEnabled=false;ctx.drawImage(c,e.x*k,e.y*k,e.w*k,e.h*k);
      }catch(err){ctx.font=`${3*k}px sans-serif`;ctx.textAlign="left";ctx.fillText("Barcode ungültig",e.x*k,e.y*k);}
    }else if(e.t==="qr"){
      try{const q=qrcode(0,"M");q.addData(e.data||" ");q.make();const n=q.getModuleCount(),m=e.w*k/n;
        for(let r=0;r<n;r++)for(let c=0;c<n;c++)if(q.isDark(r,c))ctx.fillRect(Math.floor(e.x*k+c*m),Math.floor(e.y*k+r*m),Math.ceil(m),Math.ceil(m));
      }catch(err){}
    }else if(e.t==="line"){
      ctx.lineWidth=Math.max(1,e.stroke*k);ctx.beginPath();ctx.moveTo(e.x*k,e.y*k);ctx.lineTo((e.x+e.w)*k,(e.y+(e.h||0))*k);ctx.stroke();
    }else if(e.t==="box"){
      ctx.lineWidth=Math.max(1,e.stroke*k);ctx.strokeRect(e.x*k,e.y*k,e.w*k,e.h*k);
    }else if(e.t==="image"&&e.src){
      const im=imgCache.get(e.src);
      if(im&&im.complete&&im.naturalWidth){
        if(!e.invert)ctx.drawImage(im,e.x*k,e.y*k,e.w*k,e.h*k);
        else{const w=Math.max(1,Math.round(e.w*k)),h=Math.max(1,Math.round(e.h*k)),t=document.createElement("canvas");t.width=w;t.height=h;
          const tx=t.getContext("2d");tx.fillStyle="#fff";tx.fillRect(0,0,w,h);tx.drawImage(im,0,0,w,h);
          const d=tx.getImageData(0,0,w,h);for(let i=0;i<d.data.length;i+=4){d.data[i]=255-d.data[i];d.data[i+1]=255-d.data[i+1];d.data[i+2]=255-d.data[i+2];}
          tx.putImageData(d,0,0);ctx.drawImage(t,e.x*k,e.y*k,w,h);}
      }
    }
    if(!forPrint&&e.id===S.sel){
      const b=bounds(e);ctx.save();ctx.setLineDash([4,3]);ctx.lineWidth=1.5;ctx.strokeStyle="#00a33e";
      ctx.strokeRect(b.x*k-2,b.y*k-2,b.w*k+4,b.h*k+4);ctx.restore();ctx.strokeStyle="#000";
    }
  }
}
function bounds(e){
  if(e.t==="text"){const n=String(e.text).split("\n").length;return{x:e.x,y:e.y,w:e.w,h:e.size*1.15*n};}
  if(e.t==="qr")return{x:e.x,y:e.y,w:e.w,h:e.w};
  if(e.t==="line")return{x:e.x,y:e.y-1,w:e.w,h:Math.max(2,e.h||0)};
  return{x:e.x,y:e.y,w:e.w,h:e.h};
}
// Kurzwerte rechts in den zugeklappten Gruppen
function kurzwerte(){const W=Bedienung.wert,n=S.els.length;
  W("kVorlage","auswählen, merken");W("kElemente",n===1?"1 Element":n+" Elemente");W("kMotive","auch Erzgebirge");W("kLogos",typeof LOGOS_ZAHL==="number"&&LOGOS_ZAHL?String(LOGOS_ZAHL):"hochladen");
  W("kSl",$("slStatusTxt").textContent);W("kEtikett",S.w+" × "+S.h+" mm");W("kDrucker",PRINTERS[S.printer].name);W("kDruck",$("copies").value+" Stück");}
var LOGOS_ZAHL=0;
let viewK=8;
const maxH=()=>Math.max(80,$("cv").parentElement.clientHeight-34);
function render(){
  kurzwerte();
  if(S.mode==="sl")return slRender();
  const cv=$("cv"),stageW=Math.min(cv.parentElement.clientWidth-36,900);
  viewK=Math.max(2,Math.min(22,stageW/S.w,maxH()/S.h));
  const dpr=window.devicePixelRatio||1;
  cv.width=Math.round(S.w*viewK*dpr);cv.height=Math.round(S.h*viewK*dpr);
  cv.style.width=S.w*viewK+"px";cv.style.height=S.h*viewK+"px";
  const ctx=cv.getContext("2d");ctx.setTransform(dpr,0,0,dpr,0,0);drawLabel(ctx,viewK,false);
  const d=dims(),p=PRINTERS[S.printer];
  $("ruler").textContent=`${S.w} × ${S.h} mm`;
  $("meta").textContent=`${p.name}: ${S.rot?d.h:d.w} × ${S.rot?d.w:d.h} Punkte bei ${p.dpi} dpi`;
}
function renderPrinters(){
  $("printers").innerHTML=Object.entries(PRINTERS).map(([k,p])=>`<button class="pbtn" data-p="${k}" aria-pressed="${S.printer===k}"><b>${p.name}</b><small>${p.info}</small></button>`).join("");
}
function renderSizes(){
  $("sizes").innerHTML=SIZES.map(([w,h])=>`<button class="chip" data-s="${w}x${h}" aria-pressed="${S.w===w&&S.h===h}">${w}×${h}</button>`).join("");
  $("lw").value=S.w;$("lh").value=S.h;$("media").value=S.media;$("rot").checked=S.rot;Bedienung.zeige();
}
const KIND={text:"Text",barcode:"Barcode",qr:"QR-Code",image:"Bild",line:"Linie",box:"Rahmen"};
function label(e){return e.t==="text"?e.text:e.t==="barcode"||e.t==="qr"?e.data:e.t==="image"?(e.name||"Bild"):`${e.w} mm`;}
function renderEls(){
  $("els").innerHTML=S.els.length?S.els.map(e=>`<button class="el" data-id="${e.id}" aria-pressed="${e.id===S.sel}"><span class="k">${KIND[e.t]}</span><span class="v">${esc(label(e))}</span></button>`).join(""):`<div class="note">Noch keine Elemente. Füge oben Text, Barcode oder QR-Code hinzu.</div>`;
  renderProps();
}
function esc(s){return String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
function num(id,lab,v,step=0.5){return`<label for="${id}">${lab}<input id="${id}" data-f="${id.slice(2)}" type="number" step="${step}" value="${+(+v).toFixed(2)}"></label>`;}
function renderProps(){
  const e=S.els.find(x=>x.id===S.sel),P=$("props");
  if(!e){P.innerHTML=`<div class="note">Element anklicken oder auf dem Etikett antippen, um es zu bearbeiten. Ziehen verschiebt es.</div>`;return;}
  let h="";
  if(e.t==="text")h+=`<label for="p_text">Text<textarea id="p_text" data-f="text">${esc(e.text)}</textarea></label>
    <div class="row">${num("p_size","Schrift mm",e.size,0.1)}<label for="p_align">Ausrichtung<select id="p_align" data-f="align">
    ${["left","center","right"].map(a=>`<option value="${a}"${e.align===a?" selected":""}>${{left:"links",center:"Mitte",right:"rechts"}[a]}</option>`).join("")}</select></label></div>
    <label class="check" for="p_bold"><input type="checkbox" id="p_bold" data-f="bold"${e.bold?" checked":""}> Fett</label>`;
  if(e.t==="barcode")h+=`<label for="p_data">Inhalt (Code 128)<input id="p_data" data-f="data" value="${esc(e.data)}"></label>
    <label class="check" for="p_text2"><input type="checkbox" id="p_text2" data-f="text"${e.text?" checked":""}> Ziffern darunter</label>`;
  if(e.t==="qr")h+=`<label for="p_data">Inhalt (Text oder Link)<input id="p_data" data-f="data" value="${esc(e.data)}"></label>`;
  if(e.t==="image")h+=`<label for="p_file">Bild wählen<input id="p_file" type="file" accept="image/*"></label>
    <label class="check" for="p_invert"><input type="checkbox" id="p_invert" data-f="invert"${e.invert?" checked":""}> Farben umkehren</label>
    ${e.src?`<button class="btn" id="keepLogo">In Logos merken</button>`:""}`;
  h+=`<div class="row">${num("p_x","X mm",e.x)}${num("p_y","Y mm",e.y)}${num("p_w",e.t==="qr"?"Größe mm":"Breite mm",e.w)}${e.t==="barcode"||e.t==="image"||e.t==="box"?num("p_h","Höhe mm",e.h):""}${e.t==="line"||e.t==="box"?num("p_stroke","Stärke mm",e.stroke,0.1):""}</div>
  <div class="row"><button class="btn" id="dup">Duplizieren</button><button class="btn" id="center">Waagrecht mittig</button><button class="btn danger" id="del">Löschen</button></div>`;
  P.innerHTML=h;Bedienung.felder(P);
}
document.addEventListener("click",ev=>{
  const t=ev.target.closest("button");if(!t)return;
  if(t.dataset.p){S.printer=t.dataset.p;renderPrinters();clampSize();render();persist();}
  else if(t.dataset.s){const[w,h]=t.dataset.s.split("x").map(Number);S.w=w;S.h=h;clampSize();renderSizes();render();persist();}
  else if(t.dataset.add)addEl(t.dataset.add);
  else if(t.dataset.id){S.sel=+t.dataset.id;renderEls();render();}
  else if(t.id==="del"){S.els=S.els.filter(e=>e.id!==S.sel);S.sel=S.els[0]?.id||0;renderEls();render();persist();}
  else if(t.id==="dup"){const e=S.els.find(x=>x.id===S.sel);if(e){const c={...e,id:uid++,y:e.y+3};S.els.push(c);S.sel=c.id;renderEls();render();persist();}}
  else if(t.id==="center"){const e=S.els.find(x=>x.id===S.sel);if(e){e.x=+((S.w-e.w)/2).toFixed(2);renderProps();render();persist();}}
  else if(t.id==="keepLogo"){const e=S.els.find(x=>x.id===S.sel),im=e&&imgCache.get(e.src);
    if(e&&im)addLogo({src:e.src,name:e.name||"Logo",ratio:(im.naturalHeight||1)/(im.naturalWidth||1)});}
  else if(t.id==="saveDesign"){try{localStorage.setItem("etikettwerk.entwurf",JSON.stringify(snap()));say("Entwurf gemerkt","ok");}catch(e){say("Speichern geht in diesem Browser nicht","err");}}
  else if(t.id==="loadDesign"){try{const d=JSON.parse(localStorage.getItem("etikettwerk.entwurf")||"null");if(d){restore(d);say("Entwurf geladen","ok");}else say("Noch kein Entwurf gemerkt","warn");}catch(e){say("Kein Entwurf lesbar","err");}}
  else if(t.id==="connect")connect();
  else if(t.id==="disconnect")disconnect();
  else if(t.id==="print")printLabel();
});
function addEl(kind){
  const base={text:{t:"text",x:2,y:2,w:S.w-4,size:4,bold:false,align:"left",text:"Neuer Text"},
    barcode:{t:"barcode",x:2,y:S.h-12,w:S.w-4,h:10,data:"123456789",text:true},
    qr:{t:"qr",x:S.w-14,y:2,w:12,data:"https://"},
    image:{t:"image",x:2,y:2,w:15,h:15,src:"",name:"Bild"},
    line:{t:"line",x:2,y:S.h/2,w:S.w-4,h:0,stroke:0.4},
    box:{t:"box",x:1,y:1,w:S.w-2,h:S.h-2,stroke:0.5}}[kind];
  const e={...base,id:uid++};S.els.push(e);S.sel=e.id;renderEls();render();persist();
}
document.addEventListener("input",ev=>{
  const t=ev.target;
  if(t.dataset.f){const e=S.els.find(x=>x.id===S.sel);if(!e)return;const f=t.dataset.f;
    e[f]=t.type==="checkbox"?t.checked:t.type==="number"?(parseFloat(t.value)||0):t.value;
    const b=document.querySelector(`.el[data-id="${e.id}"] .v`);if(b)b.textContent=label(e);
    render();persist();return;}
  if(t.id==="lw"||t.id==="lh"){S.w=Math.max(10,+$("lw").value||S.w);S.h=Math.max(5,+$("lh").value||S.h);clampSize(true);
    document.querySelectorAll(".chip").forEach(c=>c.setAttribute("aria-pressed",c.dataset.s===`${S.w}x${S.h}`));render();persist();}
  if(t.id==="tpl"){if(S.mode==="sl")slFreiModus();setEls(tpl(t.value));renderEls();render();persist();say("Vorlage geladen","ok");}
  if(t.id==="media"){S.media=+t.value;persist();}
  if(t.id==="rot"){S.rot=t.checked;render();persist();}
  if(t.id==="copies")kurzwerte();
});
function readImage(f){
  return new Promise((ok,fail)=>{
    const r=new FileReader();
    r.onerror=()=>fail(new Error("Datei nicht lesbar"));
    r.onload=()=>{const im=new Image();
      im.onerror=()=>fail(new Error("Kein gültiges Bild"));
      im.onload=()=>{
        const iw=im.naturalWidth||800,ih=im.naturalHeight||800,s=Math.min(1,800/Math.max(iw,ih));
        const c=document.createElement("canvas");c.width=Math.max(1,Math.round(iw*s));c.height=Math.max(1,Math.round(ih*s));
        c.getContext("2d").drawImage(im,0,0,c.width,c.height);
        const src=c.toDataURL("image/png"),out=new Image();
        out.onload=()=>{imgCache.set(src,out);ok({src,ratio:c.height/c.width,name:f.name.replace(/\.[^.]+$/,"")});};out.src=src;
      };im.src=r.result;};
    r.readAsDataURL(f);
  });
}
// Weißen bzw. durchsichtigen Rand um ein Logo abschneiden, damit es bündig mit der Schrift sitzt
const trimCache=new Map();
function trimLogo(src){if(trimCache.has(src))return Promise.resolve(trimCache.get(src));
  return new Promise(ok=>{const im=new Image();const fertig=r=>{trimCache.set(src,r);ok(r);};
    im.onerror=()=>ok({src,ratio:0});
    im.onload=()=>{const w=im.naturalWidth,h=im.naturalHeight;if(!w||!h)return fertig({src,ratio:0});
      const c=document.createElement("canvas");c.width=w;c.height=h;const x=c.getContext("2d");x.drawImage(im,0,0);let d;
      try{d=x.getImageData(0,0,w,h).data;}catch(e){return fertig({src,ratio:h/w});}
      let x0=w,y0=h,x1=-1,y1=-1;
      for(let y=0;y<h;y++)for(let i=0;i<w;i++){const p=(y*w+i)*4;if(d[p+3]<40)continue;if(0.299*d[p]+0.587*d[p+1]+0.114*d[p+2]>235)continue;
        if(i<x0)x0=i;if(i>x1)x1=i;if(y<y0)y0=y;if(y>y1)y1=y;}
      if(x1<0||(x1-x0>=w-2&&y1-y0>=h-2))return fertig({src,ratio:h/w});
      const cw=x1-x0+1,ch=y1-y0+1,o=document.createElement("canvas");o.width=cw;o.height=ch;
      const ox=o.getContext("2d");ox.fillStyle="#fff";ox.fillRect(0,0,cw,ch);ox.drawImage(c,x0,y0,cw,ch,0,0,cw,ch);
      const s2=o.toDataURL("image/png"),n=new Image();n.onload=()=>{imgCache.set(s2,n);fertig({src:s2,ratio:ch/cw});};n.src=s2;};
    im.src=src;});}
// Logo antippen: Ist ein Logo/Bild ausgewählt, wird es ausgetauscht (gleiche Höhe und linke Kante).
// Sonst kommt ein neues Logo dazu – linksbündig mit der Schrift.
async function placeLogo(L){
  const t=await trimLogo(L.src),ratio=t.ratio||L.ratio||1;
  // Logos passen in ein einheitliches Feld (max. 18 × 4 mm), damit lange und kurze Logos gleich wirken
  const fit=(x,mh0=4,mw0=18)=>{const mw=Math.max(4,Math.min(mw0,S.w-x-2)),mh=Math.max(2,Math.min(mh0,S.h-4));let w=mw,h=w*ratio;if(h>mh){h=mh;w=h/ratio;}return {w:+w.toFixed(1),h:+h.toFixed(1)};};
  const sel=S.els.find(x=>x.id===S.sel&&x.t==="image");
  if(sel){Object.assign(sel,{src:t.src,name:L.name,invert:false},fit(sel.x));
    renderEls();render();renderProps();persist();say(`Logo gegen ${L.name} getauscht`,"ok");return;}
  // Vorlage mit Kopfzeile: das Logo tritt an die Stelle des Herstellernamens
  const kopf=S.els.find(x=>x.t==="text"&&x.kopf);
  if(kopf){const g=fit(kopf.x,Math.min(3.6,kopf.size),Math.min(kopf.w,24));
    const e={t:"image",x:kopf.x,y:kopf.y,src:t.src,name:L.name,invert:false,id:uid++,...g};
    S.els=S.els.filter(x=>x!==kopf);S.els.unshift(e);S.sel=e.id;renderEls();render();persist();say(`${L.name} ersetzt den Herstellernamen`,"ok");return;}
  const txt=S.els.filter(x=>x.t==="text"&&x.align!=="right");
  const links=txt.length?Math.min(...txt.map(x=>x.align==="center"?2:x.x)):2;
  const g=fit(links),e={t:"image",x:links,y:2,src:t.src,name:L.name,invert:false,id:uid++,...g};
  // Sonst Platz schaffen: was oben im Weg ist, rückt nach unten – wenn es noch aufs Etikett passt
  const unten=e.y+e.h+0.8,imWeg=S.els.filter(x=>bounds(x).y<unten);
  if(imWeg.length){const oben=Math.min(...imWeg.map(x=>bounds(x).y)),d=unten-oben,tief=Math.max(...S.els.map(x=>{const b=bounds(x);return b.y+b.h;}));
    if(tief+d<=S.h-0.5)S.els.forEach(x=>{x.y=+(x.y+d).toFixed(1);});
    else say("Das Logo liegt über anderen Elementen – Elemente verschieben oder kleiner machen","warn");}
  S.els.push(e);S.sel=e.id;renderEls();render();persist();
}
document.addEventListener("change",async ev=>{
  const t=ev.target;
  if(t.id==="p_file"){const f=t.files[0];if(!f)return;
    try{const L=await readImage(f),e=S.els.find(x=>x.id===S.sel);
      e.src=L.src;e.name=L.name;e.h=+(e.w*L.ratio).toFixed(1);renderEls();render();persist();}
    catch(err){say(err.message,"err");}}
  if(t.id==="logoUp"){
    for(const f of t.files){try{const L=await readImage(f);addLogo(L);}catch(err){say(`${f.name}: ${err.message}`,"err");}}
    t.value="";}
});
// Weihnachts- und Erzgebirgsmotive: reine Schwarz-Weiß-Zeichnungen (100 × 100), damit sie auf dem Thermodrucker ohne Raster scharf werden.
// Eigene Farben: ohne Angabe schwarz, class „w“ weiß gefüllt, class „l“ nur Linie, class „k“ weiße Linie.
const MOTIVE=[
  ["tanne","Tannenbaum",'<path d="M50 5 28 34h10L20 58h12L10 84h80L68 58h12L62 34h10z"/><path d="M43 84h14v12H43z"/><circle class="w" cx="50" cy="32" r="4"/><circle class="w" cx="39" cy="50" r="4"/><circle class="w" cx="60" cy="54" r="4"/><circle class="w" cx="30" cy="75" r="4"/><circle class="w" cx="50" cy="71" r="4"/><circle class="w" cx="70" cy="75" r="4"/>'],
  ["stern","Stern",'<path d="M50 4 62 37 97 38 69 59 79 93 50 73 21 93 31 59 3 38 38 37z"/><path class="k" d="M50 22v29M50 51 78 44M50 51 67 76M50 51 33 76M50 51 22 44" stroke-width="3"/>'],
  ["flocke","Schneeflocke",'<g class="l" stroke-width="5">'+[0,60,120,180,240,300].map(a=>`<path transform="rotate(${a} 50 50)" d="M50 50V5M38 11 50 23 62 11M40 27 50 37 60 27"/>`).join("")+'</g>'],
  ["kugel","Christbaumkugel",'<path class="l" stroke-width="4" d="M50 15a6 6 0 1 1 .1 0"/><path d="M41 14h18v12H41z"/><circle cx="50" cy="60" r="36"/><path class="k" stroke-width="4" d="M17 50 28 58 39 50 50 58 61 50 72 58 83 50M17 64 28 72 39 64 50 72 61 64 72 72 83 64"/>'],
  ["geschenk","Geschenk",'<path class="l" stroke-width="6" d="M50 30C30 32 20 22 26 13S46 14 50 30C54 14 68 4 74 13S70 32 50 30"/><path d="M6 31h88v18H6zM12 53h76v42H12z"/><path class="w" d="M42 31h16v18H42zM42 53h16v42H42z"/><path d="M47 31h6v64h-6z"/>'],
  ["glocke","Glocke",'<circle class="l" stroke-width="5" cx="50" cy="11" r="6"/><path d="M50 16C27 16 25 38 23 56 22 67 17 72 9 78h82C83 72 78 67 77 56 75 38 73 16 50 16z"/><circle cx="50" cy="87" r="9"/><path class="k" stroke-width="4" d="M23 64h54M37 30C33 37 33 44 32 52"/>'],
  ["zuckerstange","Zuckerstange",'<path class="l" stroke-width="21" d="M36 87V33a18 18 0 0 1 36 0v9"/><path class="k" stroke-width="15" d="M36 87V33a18 18 0 0 1 36 0v9"/><path class="l" stroke-width="15" style="stroke-linecap:butt" stroke-dasharray="8 10" d="M36 90V33a18 18 0 0 1 36 0v11"/>'],
  ["kerze","Kerze",'<path d="M50 3C62 17 63 23 60 30a11 11 0 0 1-20 0C37 23 41 17 50 3z"/><path class="w" d="M50 18c5 7 5 10 3 13a4 4 0 0 1-6 0c-2-3-1-7 3-13z"/><path d="M48 34h4v9h-4zM36 42h28v38H36z"/><path class="k" stroke-width="4" d="M43 46v14M50 46v7"/><path d="M50 82C34 66 18 68 5 78c8 3 9 6 9 12 13 4 27 3 36-8zM50 82c16-16 32-14 45-4-8 3-9 6-9 12-13 4-27 3-36-8z"/><circle cx="50" cy="88" r="7"/>'],
  ["schneemann","Schneemann",'<path d="M33 4h34v19H33zM24 21h52v6H24z"/><circle class="o" cx="50" cy="38" r="15"/><circle class="o" cx="50" cy="73" r="23"/><path d="M33 47h34v8H33zM58 52h9v17h-9z"/><circle cx="44" cy="35" r="2.6"/><circle cx="56" cy="35" r="2.6"/><path d="M49 38l13 4-13 2z"/><circle cx="50" cy="66" r="3"/><circle cx="50" cy="76" r="3"/><circle cx="50" cy="86" r="3"/><path class="l" stroke-width="4" d="M28 67 8 52M15 57l-9 3M72 67 92 52M85 57l9 3"/>'],
  ["rentier","Rentier",'<g class="l" stroke-width="5"><path d="M40 36C34 26 24 26 19 8M29 25 12 24M23 17 32 8M60 36C66 26 76 26 81 8M71 25 88 24M77 17 68 8"/></g><path d="M34 41C22 34 12 38 9 46c8 7 18 8 25 4zM66 41c12-7 22-3 25 5-8 7-18 8-25 4z"/><path d="M50 32c-15 0-20 10-18 24 2 10 4 14 5 24 1 10 6 16 13 16s12-6 13-16c1-10 3-14 5-24 2-14-3-24-18-24z"/><circle class="w" cx="42" cy="53" r="4"/><circle class="w" cx="58" cy="53" r="4"/><ellipse class="w" cx="50" cy="79" rx="9" ry="7"/>'],
  ["muetze","Weihnachtsmütze",'<path d="M14 72C16 36 34 12 58 14c16 1 26 14 29 34-9-8-15-10-19-8 9 9 14 20 16 32z"/><circle class="o" cx="87" cy="55" r="9"/><rect class="o" x="7" y="69" width="82" height="20" rx="10"/><path class="k" stroke-width="3.5" d="M34 60c2-13 8-22 17-28"/>'],
  ["stiefel","Nikolausstiefel",'<path d="M29 26h36v32c0 6 5 8 13 10 12 3 16 9 15 19H29z"/><rect class="o" x="22" y="8" width="50" height="21" rx="9"/><path d="M27 89h67v7H27z"/><path class="k" stroke-width="4" d="M29 66c10 0 16 8 16 21"/>'],
  ["lebkuchen","Lebkuchenmann",'<g class="l" stroke-width="21"><path d="M20 47h60M43 58 32 86M57 58 68 86"/></g><circle cx="50" cy="23" r="19"/><path d="M36 38h28v32H36z"/><circle class="w" cx="43" cy="20" r="3"/><circle class="w" cx="57" cy="20" r="3"/><path class="k" stroke-width="3" d="M42 29c4 5 12 5 16 0M17 41v12M83 41v12M25 80l12 5M75 80l-12 5"/><circle class="w" cx="50" cy="50" r="3.2"/><circle class="w" cx="50" cy="62" r="3.2"/>'],
  ["ilex","Stechpalme",'<g transform="translate(50 47) scale(1.2) translate(-50 -56)"><g><path d="M47 62C40 54 36 56 28 58c1-7-2-10-9-13 5-4 5-9 1-16 7 1 11-1 14-8 5 6 9 7 16 5-2 7 1 10 6 14-6 5-7 12-9 22z"/><path class="k" stroke-width="3" d="M26 32 46 57"/></g><g transform="matrix(-1 0 0 1 100 0)"><path d="M47 62C40 54 36 56 28 58c1-7-2-10-9-13 5-4 5-9 1-16 7 1 11-1 14-8 5 6 9 7 16 5-2 7 1 10 6 14-6 5-7 12-9 22z" stroke="#fff" stroke-width="2"/><path class="k" stroke-width="3" d="M26 32 46 57"/></g><g stroke="#fff" stroke-width="2.5"><circle cx="40" cy="69" r="10"/><circle cx="60" cy="69" r="10"/><circle cx="50" cy="83" r="10"/></g></g>'],
  ["kranz","Adventskranz",'<path d="M4 74c0-9 20-15 46-15s46 6 46 15-20 19-46 19S4 83 4 74z"/><g class="o" stroke-width="3.5"><path d="M14 38h12v32H14zM36 42h12v34H36zM58 42h12v34H58zM77 38h12v32H77z"/></g><path d="M20 15c7 8 6 17 0 18-6-1-7-10 0-18zM42 19c7 8 6 17 0 18-6-1-7-10 0-18zM64 19c7 8 6 17 0 18-6-1-7-10 0-18zM83 15c7 8 6 17 0 18-6-1-7-10 0-18z"/><path class="k" stroke-width="3" d="M12 79l7 5M28 83l6 5M46 84l4 6M64 83l-4 6M82 80l-6 6"/>'],
  ["haus","Verschneites Haus",'<path d="M66 12h11v20H66z"/><path d="M50 12 6 50h11v42h66V50h11z"/><path class="k" stroke-width="5" d="M17 47 50 19 83 47"/><path class="w" d="M26 56h15v15H26zM59 56h15v15H59zM43 66h14v26H43z"/><path d="M32.5 56h2v15h-2zM65.5 56h2v15h-2zM26 62.5h15v2H26zM59 62.5h15v2H59z"/><path d="M2 91h96v5H2z"/>']  ,
  // Erzgebirge
  ["schwibbogen","Schwibbogen",'<path class="l" stroke-width="6" style="stroke-linecap:butt" d="M11 82A39 39 0 0 1 89 82"/><path d="M4 81h92v9H4z"/><path d="M48 30h4v10h-4zM69 36h4v10h-4zM27 36h4v10h-4zM84.5 51h4v10h-4zM11.5 51h4v10h-4z"/><ellipse cx="50" cy="24" rx="2.6" ry="4.2"/><ellipse cx="71" cy="30" rx="2.6" ry="4.2"/><ellipse cx="29" cy="30" rx="2.6" ry="4.2"/><ellipse cx="86.5" cy="45" rx="2.6" ry="4.2"/><ellipse cx="13.5" cy="45" rx="2.6" ry="4.2"/><path d="M50 47 40 61h5L36 74h28L55 61h5zM48 74h4v8h-4zM19 82V69l8-7 8 7v13zM65 82V69l8-7 8 7v13z"/><path class="w" d="M24 71h6v5h-6zM70 71h6v5h-6z"/>', "e"],
  ["nussknacker","Nussknacker",'<path d="M36 3h28v19H36zM32 21h36v4H32z"/><path class="k" stroke-width="3" d="M36 15h28"/><circle class="w" cx="50" cy="9" r="2.6"/><path d="M31 45h38v30H31zM21 45h8v27h-8zM71 45h8v27h-8zM36 75h12v15H36zM52 75h12v15H52zM25 90h50v7H25z"/><rect class="o" stroke-width="3.5" x="38" y="25" width="24" height="19"/><circle cx="45" cy="31" r="2"/><circle cx="55" cy="31" r="2"/><path d="M41 35h18v3H41z"/><path class="o" stroke-width="3" d="M42 42h16v8l-8 6-8-6z"/><path d="M45 38v5M50 38v5M55 38v5" class="l" stroke-width="1.5"/><circle class="w" cx="50" cy="62" r="2.4"/><path class="k" stroke-width="3" d="M31 70h38"/>', "e"],
  ["raeuchermann","Räuchermännchen",'<path d="M30 46h32l7 34H23z"/><path class="l" stroke-width="8" d="M33 52 20 66M59 52 72 62"/><circle class="o" stroke-width="3.5" cx="46" cy="35" r="11"/><path d="M34 8h24v15H34zM28 22h36v4H28z"/><circle cx="42" cy="34" r="1.9"/><circle cx="50" cy="34" r="1.9"/><path class="l" stroke-width="3.5" d="M50 41h17"/><path d="M64 31h8v11h-8z"/><path class="l" stroke-width="3.5" d="M68 25c-6-5 6-9 0-15M79 21c-5-4 5-8 0-13"/><circle class="w" cx="46" cy="58" r="2.5"/><circle class="w" cx="46" cy="68" r="2.5"/><path d="M31 80h11v10H31zM50 80h11v10H50zM21 90h50v7H21z"/>', "e"],
  ["pyramide","Weihnachtspyramide",'<path d="M50 12 16 5v11zM50 12 84 5v11z"/><path d="M48.5 9h3v73h-3zM50 20 33 33h34zM34 33h32v4H34zM24 55h52v4H24zM5 80h90v6H5zM13 86h10v9H13zM77 86h10v9H77zM7 66h4v14H7zM89 66h4v14h-4z"/><path class="l" stroke-width="3" d="M37 36 28 55M63 36 72 55M28 58 19 80M72 58 81 80"/><ellipse cx="9" cy="60" rx="2.4" ry="3.9"/><ellipse cx="91" cy="60" rx="2.4" ry="3.9"/><circle cx="40" cy="43" r="2.8"/><path d="M40 45l5 10H35z"/><circle cx="60" cy="43" r="2.8"/><path d="M60 45l5 10H55z"/><circle cx="33" cy="65" r="3.2"/><path d="M33 67l6 13H27z"/><circle cx="67" cy="65" r="3.2"/><path d="M67 67l6 13H61z"/>', "e"],
  ["engel","Lichterengel",'<path d="M44 42C34 16 14 14 6 30c10 0 16 8 22 18zM56 42C66 16 86 14 94 30c-10 0-16 8-22 18z"/><path d="M42 40h16l18 53H24z"/><path class="l" stroke-width="5" d="M43 47 25 68M57 47 75 68"/><path d="M21.5 56h5v13h-5zM73.5 56h5v13h-5z"/><ellipse cx="24" cy="50.5" rx="2.4" ry="3.9"/><ellipse cx="76" cy="50.5" rx="2.4" ry="3.9"/><path d="M41 22V10l5 5 4-7 4 7 5-5v12z"/><circle class="o" stroke-width="3.5" cx="50" cy="30" r="10"/><circle cx="46" cy="29" r="1.7"/><circle cx="54" cy="29" r="1.7"/><circle class="w" cx="50" cy="60" r="2.6"/><circle class="w" cx="42" cy="74" r="2.6"/><circle class="w" cx="58" cy="74" r="2.6"/><circle class="w" cx="50" cy="84" r="2.6"/><circle class="w" cx="35" cy="86" r="2.6"/><circle class="w" cx="65" cy="86" r="2.6"/>', "e"],
  ["bergmann","Lichterbergmann",'<path d="M36 41h28v28H36z"/><path class="l" stroke-width="6" d="M38 45 24 60M62 45 76 60"/><path d="M21 44h5v16h-5zM74 44h5v16h-5z"/><ellipse cx="23.5" cy="38.5" rx="2.4" ry="3.9"/><ellipse cx="76.5" cy="38.5" rx="2.4" ry="3.9"/><circle class="o" stroke-width="3.5" cx="50" cy="31" r="10"/><path d="M40 4h20v19H40z"/><path class="k" stroke-width="2.5" d="M45 9l10 9M55 9 45 18"/><circle cx="46" cy="31" r="1.7"/><circle cx="54" cy="31" r="1.7"/><circle class="w" cx="50" cy="48" r="2.2"/><circle class="w" cx="50" cy="56" r="2.2"/><path class="k" stroke-width="3" d="M36 64h28"/><rect class="o" stroke-width="3.5" x="38" y="69" width="10" height="18"/><rect class="o" stroke-width="3.5" x="52" y="69" width="10" height="18"/><path d="M35 85h14v6H35zM51 85h14v6H51zM25 91h50v6H25z"/>', "e"],
  ["spanbaum","Spanbaum",'<path d="M48 6h4v84h-4zM30 88h40v8H30z"/><g class="l" stroke-width="3.5">'+[[14,9],[26,15],[38,21],[50,27],[62,33],[74,39]].map(([y,w])=>`<path d="M50 ${y}Q${50-w} ${y} ${50-w} ${y+8}a3 3 0 1 0 3-3M50 ${y}Q${50+w} ${y} ${50+w} ${y+8}a3 3 0 1 1-3-3"/>`).join("")+'</g>', "e"],
  ["kirche","Seiffener Kirche",'<path d="M50 3 37 17h26zM41 17h18v14H41zM38 30h24l20 29H18zM25 59h50v34H25zM8 92h84v5H8z"/><path class="w" d="M47 21h6v7h-6zM32 68h8v14h-8zM60 68h8v14h-8zM46 74h8v19h-8z"/><path class="k" stroke-width="2.5" d="M18 59h64M43 62v29M57 62v29"/>', "e"],
  ["schlaegel","Schlägel und Eisen",'<g transform="rotate(-40 50 52)"><path d="M47 16h6v76h-6zM35 12h30v15H35z"/></g><g transform="rotate(40 50 52)" stroke="#fff" stroke-width="2.5"><path d="M47 16h6v76h-6zM31 19.5 43 12h22v15H43z"/></g>', "e"]
].map(([id,name,z,gruppe="w"])=>({id,name,gruppe,ratio:1,src:"data:image/svg+xml,"+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600" viewBox="0 0 100 100"><style>.w{fill:#fff}.l{fill:none;stroke:#000;stroke-linecap:round;stroke-linejoin:round}.k{fill:none;stroke:#fff;stroke-linecap:round;stroke-linejoin:round}.o{fill:#fff;stroke:#000;stroke-width:4.5}</style>'+z+'</svg>')}));
MOTIVE.forEach(m=>{const im=new Image();im.onload=()=>render();im.src=m.src;imgCache.set(m.src,im);});
function motivEl(id,x,y,g){const m=MOTIVE.find(q=>q.id===id);return {t:"image",x:+x.toFixed(1),y:+y.toFixed(1),w:+g.toFixed(1),h:+g.toFixed(1),src:m.src,name:m.name,invert:false};}
// Motiv antippen: ausgewähltes Motiv austauschen, sonst neues in eine freie Ecke (sonst mittig) setzen
function placeMotiv(m){
  const sel=S.els.find(x=>x.id===S.sel&&x.t==="image"&&MOTIVE.some(q=>q.src===x.src));
  if(sel){Object.assign(sel,{src:m.src,name:m.name});renderEls();render();renderProps();persist();say(`Motiv gegen ${m.name} getauscht`,"ok");return;}
  const W=S.w,H=S.h,rand=1.5,belegt=S.els.filter(x=>x.t!=="box").map(bounds);
  const frei=(x,y,g)=>belegt.every(b=>x+g<=b.x||b.x+b.w<=x||y+g<=b.y||b.y+b.h<=y);
  let ort=null;const gross=Math.min(H-2*rand,W*0.4);
  for(let g=gross;g>=6&&!ort;g-=1)for(const [x,y] of [[W-rand-g,H-rand-g],[rand,H-rand-g],[W-rand-g,rand],[rand,rand]])if(frei(x,y,g)){ort=[x,y,g];break;}
  const voll=!ort;if(voll){const g=Math.min(H,W)*0.45;ort=[(W-g)/2,(H-g)/2,g];}
  const e={...motivEl(m.id,...ort),id:uid++};S.els.push(e);S.sel=e.id;renderEls();render();persist();
  say(voll?`${m.name} liegt über anderen Elementen – verschieben oder kleiner machen`:`${m.name} eingefügt`,voll?"warn":"ok");
}
$("motive").querySelectorAll("[data-gruppe]").forEach(g=>{g.innerHTML=MOTIVE.filter(m=>m.gruppe===g.dataset.gruppe).map(m=>`<div class="logo" data-motiv="${m.id}" role="button" tabindex="0" title="${m.name}" aria-label="${m.name} einsetzen"><img src="${m.src}" alt=""></div>`).join("");});
$("motive").addEventListener("click",ev=>{const t=ev.target.closest("[data-motiv]");if(t)placeMotiv(MOTIVE.find(m=>m.id===t.dataset.motiv));});
$("motive").addEventListener("keydown",ev=>{if((ev.key==="Enter"||ev.key===" ")&&ev.target.dataset.motiv){ev.preventDefault();ev.target.click();}});
let LOGOS=[];
function loadLogos(){try{LOGOS=JSON.parse(localStorage.getItem("etikettwerk.logos")||"[]");}catch(e){LOGOS=[];}
  LOGOS.forEach(L=>{if(!imgCache.has(L.src)){const im=new Image();im.onload=render;im.src=L.src;imgCache.set(L.src,im);}});}
function saveLogos(){try{localStorage.setItem("etikettwerk.logos",JSON.stringify(LOGOS));return true;}
  catch(e){say("Logo-Speicher ist voll oder gesperrt. Lösche ein Logo oder nimm eine kleinere Datei.","err");return false;}}
function addLogo(L){
  if(LOGOS.some(x=>x.src===L.src)){say("Dieses Logo ist schon gespeichert","warn");return;}
  LOGOS.push({id:Date.now().toString(36)+Math.random().toString(36).slice(2,6),name:L.name,src:L.src,ratio:L.ratio});
  if(saveLogos()){renderLogos();say(`Logo „${L.name}“ gespeichert`,"ok");}else LOGOS.pop();
}
function renderLogos(){
  LOGOS_ZAHL=LOGOS.length;kurzwerte();
  $("logos").innerHTML=LOGOS.map(L=>`<div class="logo" data-logo="${L.id}" role="button" tabindex="0" title="${esc(L.name)}" aria-label="Logo ${esc(L.name)} einsetzen">
      <img src="${L.src}" alt=""><button class="x" data-dellogo="${L.id}" aria-label="Logo ${esc(L.name)} löschen">×</button></div>`).join("")
    +`<label class="logo up" for="logoUp">Logo<br>hochladen<input id="logoUp" type="file" accept="image/*" multiple></label>`;
}
$("logos").addEventListener("click",ev=>{
  const del=ev.target.closest("[data-dellogo]");
  if(del){ev.stopPropagation();const id=del.dataset.dellogo;
    if(del.dataset.armed){LOGOS=LOGOS.filter(L=>L.id!==id);saveLogos();renderLogos();say("Logo gelöscht","ok");}
    else{del.dataset.armed="1";del.textContent="?";say("Zum Löschen nochmal auf ? tippen","warn");setTimeout(()=>{if(del.isConnected){delete del.dataset.armed;del.textContent="×";}},3000);}
    return;}
  const t=ev.target.closest("[data-logo]");if(t){const L=LOGOS.find(x=>x.id===t.dataset.logo);if(L)placeLogo(L);}
});
$("logos").addEventListener("keydown",ev=>{if((ev.key==="Enter"||ev.key===" ")&&ev.target.dataset.logo){ev.preventDefault();ev.target.click();}});
function clampSize(quiet){
  const p=PRINTERS[S.printer],across=S.rot?S.h:S.w,maxMm=p.head/p.dpi*25.4;
  if(across>maxMm+2.5&&!quiet)say(`Hinweis: Der Druckkopf des ${p.name} ist ${maxMm.toFixed(0)} mm breit, Ränder werden abgeschnitten.`,"warn");
}
let drag=null;
$("cv").addEventListener("pointerdown",ev=>{
  if(S.mode==="sl")return;
  const r=$("cv").getBoundingClientRect(),mx=(ev.clientX-r.left)/viewK,my=(ev.clientY-r.top)/viewK;
  const hit=[...S.els].reverse().find(e=>{const b=bounds(e);return mx>=b.x&&mx<=b.x+b.w&&my>=b.y&&my<=b.y+b.h;});
  if(!hit){S.sel=0;renderEls();render();return;}
  S.sel=hit.id;drag={id:hit.id,dx:mx-hit.x,dy:my-hit.y};$("cv").setPointerCapture(ev.pointerId);renderEls();render();
});
$("cv").addEventListener("pointermove",ev=>{
  if(!drag)return;const r=$("cv").getBoundingClientRect(),e=S.els.find(x=>x.id===drag.id);
  e.x=Math.round(((ev.clientX-r.left)/viewK-drag.dx)*2)/2;e.y=Math.round(((ev.clientY-r.top)/viewK-drag.dy)*2)/2;render();
});
$("cv").addEventListener("pointerup",()=>{if(drag){drag=null;renderProps();persist();}});
function snap(){return{printer:S.printer,w:S.w,h:S.h,media:S.media,rot:S.rot,els:S.els.map(({id,...r})=>r)};}
function restore(d){Object.assign(S,{printer:d.printer||"m110",w:d.w||40,h:d.h||30,media:d.media||10,rot:!!d.rot});setEls(d.els||[]);
  S.els.forEach(e=>{if(e.t==="image"&&e.src&&!imgCache.has(e.src)){const im=new Image();im.onload=render;im.src=e.src;imgCache.set(e.src,im);}});
  renderPrinters();renderSizes();renderEls();render();}
function persist(){try{localStorage.setItem("etikettwerk.zuletzt",JSON.stringify(snap()));}catch(e){}}
async function quelle(dpi){
  if(S.mode==="sl")return slDruckCanvas(dpi);
  const k=dpi/25.4,w=Math.round(S.w*k),h=Math.round(S.h*k);
  const c=document.createElement("canvas");c.width=w;c.height=h;drawLabel(c.getContext("2d"),k,true);
  if(!S.rot)return c;
  const r=document.createElement("canvas");r.width=h;r.height=w;const rx=r.getContext("2d");rx.translate(h,0);rx.rotate(Math.PI/2);rx.drawImage(c,0,0);return r;
}
function bitmap(src,W){
  W=Math.max(8,Math.ceil(W/8)*8);const H=src.height,off=Math.floor((W-src.width)/2);
  const o=document.createElement("canvas");o.width=W;o.height=H;const ox=o.getContext("2d");ox.fillStyle="#fff";ox.fillRect(0,0,W,H);ox.drawImage(src,off,0);
  const id=ox.getImageData(0,0,W,H).data,thr=+$("thr").value,dith=$("dither").checked;
  const g=new Float32Array(W*H);for(let i=0;i<W*H;i++)g[i]=0.299*id[i*4]+0.587*id[i*4+1]+0.114*id[i*4+2];
  const wb=W/8,out=new Uint8Array(wb*H);
  for(let y=0;y<H;y++)for(let xx=0;xx<W;xx++){
    const i=y*W+xx,v=g[i],b=v<thr?1:0;
    if(dith&&v>8&&v<247){const err=v-(b?0:255);
      if(xx+1<W)g[i+1]+=err*7/16;if(y+1<H){if(xx>0)g[i+W-1]+=err*3/16;g[i+W]+=err*5/16;if(xx+1<W)g[i+W+1]+=err/16;}}
    if(b)out[y*wb+(xx>>3)]|=0x80>>(xx&7);
  }
  return{wb,h:H,data:out};
}
const enc=t=>new TextEncoder().encode(t);
function verbinden(parts){const len=parts.reduce((a,b)=>a+b.length,0),all=new Uint8Array(len);let o=0;for(const p of parts){all.set(p,o);o+=p.length;}return all;}
async function job(){
  const p=PRINTERS[S.printer],copies=Math.max(1,Math.min(99,+$("copies").value||1)),dens=+$("dens").value,parts=[];
  const src=await quelle(p.dpi);
  if(p.sprache==="tspl"){
    const r=bitmap(src,src.width),bmm=Math.round(r.wb*8/p.dpi*25.4),hmm=Math.round(r.h/p.dpi*25.4);
    const td=Math.max(1,Math.min(15,Math.floor((dens*7+5)/10))),gap=S.media===11?"GAP 0 mm, 0 mm":"GAP 4.6 mm, 0 mm";
    parts.push(enc(`SPEED 1\r\nSIZE ${bmm} mm,${hmm} mm\r\nREFERENCE 0,0\r\n${gap}\r\nOFFSET 0 mm\r\nDIRECTION 0,0\r\nDENSITY ${td}\r\nCLS\r\n`));
    for(let y0=0;y0<r.h;y0+=24){const z=Math.min(24,r.h-y0),teil=r.data.slice(y0*r.wb,(y0+z)*r.wb);
      if(teil.every(v=>v===0))continue;
      for(let i=0;i<teil.length;i++)teil[i]=~teil[i]&255;
      parts.push(enc(`BITMAP 0,${y0},${r.wb},${z},0,`),teil,enc("\r\n"));}
    parts.push(enc(`PRINT 1,${Math.min(10,copies)}\r\n`));
    return verbinden(parts);
  }
  const r=bitmap(src,p.head);
  for(let n=0;n<copies;n++){
    parts.push(new Uint8Array([0x1b,0x4e,0x0d,+$("speed").value,0x1b,0x4e,0x04,dens,0x1f,0x11,S.media]));
    parts.push(new Uint8Array([0x1d,0x76,0x30,0x00,r.wb&255,r.wb>>8,r.h&255,r.h>>8]));
    parts.push(r.data);
    parts.push(new Uint8Array([0x1f,0xf0,0x05,0x00,0x1f,0xf0,0x03,0x00]));
  }
  return verbinden(parts);
}
let dev=null,chr=null;
const SVC=[0xff00,0xffe0,0x18f0,0xae30,"49535343-fe7d-4ae5-8fa9-9fafd205e455","e7810a71-73ae-499d-8c15-faa9aef0c3f2"];
const HA={ok:false,liste:[],wahl:"",basis:"",grund:""};
// Modell eines Druckers aus der Druckbrücke (id oder Modellname) → Eintrag in PRINTERS
const haModell=id=>{const d=HA.liste.find(x=>x.id===id)||{},m=String(d.modell||id||"").toLowerCase();
  return /^m20/.test(m)?"m20p":/^m22/.test(m)?"m220":"m110";};
function haBasis(){try{if(window.parent!==window&&parent.location.origin&&parent.location.origin!=="null")return parent.location.origin;}catch(e){}
  return /^https?:$/.test(location.protocol)?location.origin:"";}
async function haLaden(){
  HA.basis=haBasis();HA.ok=false;
  if(!HA.basis){HA.grund="Druck über Home Assistant geht nur, wenn Etikettwerk in Home Assistant läuft.";return renderWeg();}
  try{const r=await fetch(HA.basis+"/api/m20_druckbruecke/drucker",{cache:"no-store"});const j=await r.json().catch(()=>({}));
    if(r.status===403)HA.grund="Über Home Assistant druckst du nur im Heimnetz, also mit der lokalen HA-Adresse. Über Nabu Casa oder Tailscale sperrt die Druckbrücke ab.";
    else if(!r.ok||!j.ok)HA.grund=r.status===404?"Die Druckbrücke ist in Home Assistant nicht eingerichtet.":(j.text||"Druckbrücke antwortet mit "+r.status);
    else{HA.ok=true;HA.liste=j.drucker||[];if(!HA.liste.some(d=>d.id===HA.wahl))HA.wahl=(HA.liste.find(d=>d.standard)||HA.liste[0]||{}).id||"";}
  }catch(e){HA.grund="Druckbrücke nicht erreichbar.";}
  if(!S.weg)S.weg=HA.ok?"ha":"bt";
  if(S.weg==="ha"&&HA.ok&&HA.wahl){const m=haModell(HA.wahl);if(S.printer!==m){S.printer=m;renderPrinters();render();}}
  renderWeg();
}
function renderWeg(){
  const w=S.weg||"bt";
  document.querySelectorAll("[data-weg]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.weg===w));
  $("haBox").hidden=w!=="ha";$("btBox").hidden=w!=="bt";
  $("haPrinters").innerHTML=HA.ok?HA.liste.map(d=>`<button class="pbtn" data-ha="${esc(d.id)}" aria-pressed="${d.id===HA.wahl}"><b>${esc(d.name)}</b><small class="${d.erreichbar?"ok":"aus"}">${d.erreichbar?"erreichbar":"nicht erreichbar"}${d.standard?" · Standard":""}${d.beschaeftigt?" · druckt":""}</small></button>`).join(""):"";
  const fehlt=HA.ok&&!HA.liste.some(d=>d.modell==="m110")?" Den M110 fügst du unter Einstellungen → Geräte & Dienste → Druckbrücke Phomemo hinzu.":"";
  $("haNote").innerHTML=HA.ok?`<b>Über die Druckbrücke und den BT-Proxy.</b> Geht auch vom iPhone, solange du im Heimnetz bist.${fehlt}`:`<b>Nicht verfügbar.</b> ${esc(HA.grund)} <button class="btn" id="haNeu" style="margin-top:6px">Erneut suchen</button>`;
  $("statusTxt").textContent=w==="ha"?(HA.ok?`${(HA.liste.find(d=>d.id===HA.wahl)||{}).name||"Kein Drucker"} über HA`:"Home Assistant nicht erreichbar"):(chr?`${dev&&dev.name||"Drucker"} verbunden`:"Nicht verbunden");
  $("status").classList.toggle("on",w==="ha"?HA.ok:!!chr);
}
function b64(u8){let s="";for(let i=0;i<u8.length;i+=0x8000)s+=String.fromCharCode.apply(null,u8.subarray(i,i+0x8000));return btoa(s);}
async function haDrucken(){
  if(!HA.ok){say(HA.grund||"Druckbrücke nicht erreichbar","err");return;}
  const bar=$("prog");bar.style.width="30%";say("Sende an Home Assistant …","");
  try{
    const src=await quelle(203.2),r=bitmap(src,src.width);
    const titel=S.mode==="sl"?((slGewaehlt()||{}).it||{}).summary||"Spulen-Etikett":(S.els.find(e=>e.t==="text")||{}).text||"Etikett";
    const res=await fetch(HA.basis+"/api/m20_druckbruecke/drucken",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({breite:r.wb*8,hoehe:r.h,daten:b64(r.data),kopien:Math.max(1,Math.min(10,+$("copies").value||1)),dichte:+$("dens").value,titel:String(titel).split("\n")[0].slice(0,80),drucker:HA.wahl})});
    const j=await res.json().catch(()=>({}));
    if(!res.ok||!j.ok)throw new Error(j.text||"Druckbrücke antwortet mit "+res.status);
    bar.style.width="100%";say(j.text||"Druckauftrag angenommen","ok");setTimeout(()=>bar.style.width="0",1500);
  }catch(e){bar.style.width="0";say("Druck über Home Assistant fehlgeschlagen: "+e.message,"err");}
}
document.addEventListener("click",ev=>{
  const w=ev.target.closest("[data-weg]");if(w){S.weg=w.dataset.weg;try{localStorage.setItem("etikettwerk.weg",S.weg);}catch(e){}
    if(S.weg==="ha"&&HA.wahl){S.printer=haModell(HA.wahl);renderPrinters();render();}renderWeg();return;}
  const h=ev.target.closest("[data-ha]");if(h){HA.wahl=h.dataset.ha;S.printer=haModell(HA.wahl);renderPrinters();render();renderWeg();return;}
  if(ev.target.closest("#haNeu")){$("haNote").textContent="Suche die Druckbrücke …";haLaden();}
});
function bleOk(){return !!(navigator.bluetooth&&navigator.bluetooth.requestDevice);}
function noteBt(){
  $("btNote").innerHTML=bleOk()
   ?`<b>Bereit.</b> Drucker einschalten, „Verbinden“ tippen und den Phomemo in der Liste wählen. Der M20 Pro bekommt dieselben TSPL-Befehle wie über die Druckbrücke.`
   :`<b>Bluetooth ist hier nicht verfügbar.</b> Gestalten geht überall, gedruckt wird nur in Chrome oder Edge am Mac oder PC, und nur wenn die Seite über https oder localhost geöffnet ist. Safari und das iPhone können kein Web-Bluetooth.`;
}
async function connect(){
  if(!bleOk()){say("Dieser Browser kann kein Web-Bluetooth. Öffne die Seite in Chrome am Mac.","err");return;}
  try{
    dev=await navigator.bluetooth.requestDevice({filters:[{namePrefix:"M110"},{namePrefix:"M220"},{namePrefix:"M221"},{namePrefix:"M20"},{namePrefix:"Q"},{namePrefix:"Mr.in"},{namePrefix:"Phomemo"}],optionalServices:SVC});
    dev.addEventListener("gattserverdisconnected",()=>{chr=null;setStatus(false);});
    const srv=await dev.gatt.connect();chr=null;
    for(const s of await srv.getPrimaryServices()){
      for(const c of await s.getCharacteristics()){if(c.properties.writeWithoutResponse||c.properties.write){chr=c;break;}}
      if(chr)break;
    }
    if(!chr)throw new Error("Keine beschreibbare Schnittstelle gefunden");
    const n=dev.name||"";if(/M20/i.test(n)){S.printer="m20p";renderPrinters();render();}else if(/M22\d/i.test(n)){S.printer="m220";renderPrinters();render();}else if(/M110/i.test(n)){S.printer="m110";renderPrinters();render();}
    setStatus(true,n);say("Verbunden","ok");
  }catch(e){
    if(e.name==="NotFoundError")say("Keinen Drucker gewählt","warn");
    else if(e.name==="SecurityError")say("Bluetooth ist in diesem Fenster gesperrt. Öffne die Datei direkt in Chrome.","err");
    else say("Verbindung fehlgeschlagen: "+e.message,"err");
  }
}
function disconnect(){if(dev&&dev.gatt.connected)dev.gatt.disconnect();chr=null;setStatus(false);}
function setStatus(on,n){if(S.weg==="ha")return renderWeg();$("status").classList.toggle("on",on);$("statusTxt").textContent=on?`${n||"Drucker"} verbunden`:"Nicht verbunden";}
async function printLabel(){
  if(S.weg==="ha")return haDrucken();
  if(!chr){say("Erst mit dem Drucker verbinden","warn");return;}
  let data;try{data=await job();}catch(e){say("Etikett konnte nicht erstellt werden: "+e.message,"err");return;}
  const CH=180,bar=$("prog");
  say("Drucke …","");
  try{
    for(let i=0;i<data.length;i+=CH){
      const part=data.slice(i,i+CH);
      if(chr.properties.writeWithoutResponse)await chr.writeValueWithoutResponse(part);else await chr.writeValue(part);
      if(i%(CH*20)===0)await new Promise(r=>setTimeout(r,12));
      bar.style.width=Math.round((i+CH)/data.length*100)+"%";
    }
    bar.style.width="100%";say(`Gesendet: ${(data.length/1024).toFixed(1)} KB`,"ok");
    setTimeout(()=>bar.style.width="0",1500);
  }catch(e){say("Druck abgebrochen: "+e.message,"err");bar.style.width="0";}
}
function say(t,c){const m=$("msg");m.textContent=t;m.className="msg "+(c||"");}
const SL={items:[],uid:"",fmt:"classic",hoch:false,slots:null,q:"",vor:null,lauf:0};
const slSlug=n=>String(n||"").trim().toLowerCase().replace(/ä/g,"ae").replace(/ö/g,"oe").replace(/ü/g,"ue").replace(/ß/g,"ss").replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"");
function slBase(){let b=($("slUrl").value||"").trim().replace(/\/+$/,"");if(b&&!/^https?:\/\//i.test(b))b="https://"+b;return b.replace(/\/app$/,"");}
function slStandardUrl(){return /\.ts\.net$/.test(location.hostname)&&/schichtlohn/.test(location.hostname)?location.origin:"";}
const slAufHA=()=>/^\/local\//.test(location.pathname);
window.LAGER={logoUrls(name){const s=slSlug(name);if(!s)return [];const out=[],ext=["png","webp","svg","jpg"];
  if(slAufHA())ext.forEach(e=>out.push({u:"/local/hersteller/"+s+"."+e}));
  const b=slBase();if(b)ext.forEach(e=>out.push({u:b+"/hersteller/"+s+"."+e}));return out;}};
function slOpt(){try{const o=JSON.parse(localStorage.getItem("etikettwerk.sl")||"{}")||{};return o;}catch(e){return {};}}
function slOptSave(){try{localStorage.setItem("etikettwerk.sl",JSON.stringify({url:$("slUrl").value.trim(),fmt:SL.fmt,hoch:SL.hoch,slots:SL.slots}));}catch(e){}}
function slStatus(t,on){$("slStatus").classList.toggle("on",!!on);$("slStatusTxt").textContent=t;kurzwerte();}
async function slFetch(pfad,opt){const r=await fetch(slBase()+pfad,Object.assign({headers:{"Content-Type":"application/json"}},opt||{}));
  if(!r.ok)throw new Error(r.status===401?"Der Server verlangt einen Schlüssel":"Server antwortet mit "+r.status);return r.json();}
const slDesc=it=>{try{return JSON.parse(it.description||"{}")||{};}catch(e){return {};}};
let slLib=null;
function slLibLaden(){if(window.Etikett)return Promise.resolve();if(slLib)return slLib;
  slLib=fetch(slBase()+"/app/").then(r=>{if(!r.ok)throw new Error("App antwortet mit "+r.status);return r.text();}).then(t=>{
    const a=t.indexOf("window.Etikett=(()=>{");if(a<0)throw new Error("Etikett-Teil in SchichtLohn nicht gefunden");
    const b=t.indexOf("\n})();",a);if(b<0)throw new Error("Etikett-Teil unvollständig");
    (0,eval)(t.slice(a,b+6));if(!window.Etikett)throw new Error("Etikett-Teil fehlt");}).catch(e=>{slLib=null;throw e;});return slLib;}
async function slLaden(){
  if(!slBase()){say("Trag die Adresse des SchichtLohn-Servers ein","warn");return;}
  slStatus("Lädt …");
  try{const r=await slFetch("/api/listen/todo.filament");
    SL.items=(r.items||[]).map(it=>({it,d:slDesc(it)})).filter(x=>x.d.material&&!x.d.typ)
      .sort((a,b)=>(a.d.hersteller||"").localeCompare(b.d.hersteller||"","de")||(a.it.summary||"").localeCompare(b.it.summary||"","de"));
    await slLibLaden();if(!Etikett.formatVon(SL.fmt))SL.fmt="classic";slStatus(`${SL.items.length} Sorten`,true);$("slBody").hidden=false;slOptSave();slListe();slFormate();slSlotsZeichnen();
  }catch(e){slStatus("Fehler");
    const tip=location.protocol==="https:"&&/^http:/.test(slBase())?" Die Seite läuft über https, der Server über http – der Browser blockt das. Nimm die Tailscale-Adresse mit https.":
      " Prüfe die Adresse und ob dieser Rechner im Tailnet ist.";
    say("SchichtLohn nicht erreichbar: "+e.message+"."+tip,"err");}
}
function slRest(d){const sp=Number.isFinite(Number(d.spulen))?Number(d.spulen):1,gew=Number(d.gewicht)>0?Number(d.gewicht):1000;
  const rs=(Array.isArray(d.reste)?d.reste:[]).map(Number).filter(x=>x>0&&x<gew).slice(0,Math.max(0,sp));return rs.length?Math.round(Math.min(...rs)):0;}
function slSorte(x){const d=x.d,n=v=>{if(v===null||v===undefined||v==="")return -1;const z=Number(v);return Number.isFinite(z)?z:-1;};
  return {hersteller:d.hersteller||"",material:d.material||"",besonderheiten:Array.isArray(d.besonderheiten)?d.besonderheiten:[],farbe:d.farbe||"",hex:d.hex||"",fcode:d.fcode?String(d.fcode):"",summary:x.it.summary||"",
    duese_min:n(d.duese_min),duese_max:n(d.duese_max),bett_min:n(d.bett_min),bett_max:n(d.bett_max),trocknen_c:n(d.trocknen_c),trocknen_h:n(d.trocknen_h),
    flow:n(d.flow),td:n(d.td),mvs:n(d.mvs),k:n(d.k),kammer:n(d.kammer),schwund:n(d.schwund),buegeln_tempo:n(d.buegeln_tempo),buegeln_flow:n(d.buegeln_flow),
    ams:d.ams===true||d.ams===false?d.ams:null,ams_modelle:d.ams_modelle?String(d.ams_modelle):"",sku:d.sku?String(d.sku):"",
    durchmesser:Number(d.durchmesser)||1.75,gewicht:Number(d.gewicht)>0?Number(d.gewicht):1000,leer_g:n(d.leer_g),ort:d.ort||"",getrocknet:d.getrocknet||""};}
function slListe(){
  const q=SL.q.toLowerCase().split(/\s+/).filter(Boolean);
  const l=SL.items.filter(x=>{const t=[x.it.summary,x.d.hersteller,x.d.material,x.d.farbe,(x.d.besonderheiten||[]).join(" ")].join(" ").toLowerCase();return q.every(w=>t.includes(w));});
  $("slList").innerHTML=l.length?l.map(x=>{const sp=Number.isFinite(Number(x.d.spulen))?Number(x.d.spulen):1;const hex=/^#[0-9a-f]{6}$/i.test(x.d.hex||"")?x.d.hex:"#888888";
    return `<button class="sp" data-sl="${esc(x.it.uid)}" aria-pressed="${x.it.uid===SL.uid}"><span class="dot" style="background:${hex}"></span><span class="n">${esc(x.it.summary||x.d.material)}</span><span class="c">${sp} ${sp===1?"Rolle":"Rollen"}</span></button>`;}).join("")
    :`<div class="note">Keine Sorte passt zur Suche.</div>`;
}
function slFormate(){$("slFmt").innerHTML=Object.entries(Etikett.FORMATE).map(([k,f])=>`<button class="chip" data-slf="${k}" aria-pressed="${k===SL.fmt}">${esc(f.name)} ${f.b}×${f.h}</button>`).join("");$("slHoch").checked=SL.hoch;}
function slSlotsZeichnen(){
  if(!Array.isArray(SL.slots))SL.slots=Etikett.STANDARD_SLOTS.slice(0,4);while(SL.slots.length<4)SL.slots.push("keine");
  const f=Etikett.formatVon(SL.fmt)||Etikett.FORMATE.classic;
  setTimeout(()=>Bedienung.felder($("slSlots")));
  $("slSlots").innerHTML=f.werte?SL.slots.slice(0,4).map((v,i)=>`<label for="slSlot${i}">Zeile ${i+1}<select id="slSlot${i}" data-slot="${i}">${Etikett.FELDER.map(([k,t])=>`<option value="${k}"${k===v?" selected":""}>${esc(t)}</option>`).join("")}<option value="keine"${v==="keine"?" selected":""}>Keine</option></select></label>`).join("")
    :`<div class="note" style="grid-column:1/-1">Dieses Format zeigt keine Zusatzzeilen.</div>`;
}
const slGewaehlt=()=>SL.items.find(x=>x.it.uid===SL.uid);
const slNeueId=()=>{const z="ABCDEFGHJKLMNPQRSTUVWXYZ23456789";const a=crypto.getRandomValues(new Uint8Array(6));return "SL-"+Array.from(a,b=>z[b%32]).join("");};
async function slIdSichern(x){if(x.d.sl_id)return String(x.d.sl_id);
  const id=slNeueId(),d=Object.assign({},x.d,{sl_id:id});
  try{await slFetch("/api/listen/todo.filament",{method:"POST",body:JSON.stringify({service:"update_item",data:{item:x.it.uid,description:JSON.stringify(d)}})});
    x.d=d;x.it.description=JSON.stringify(d);return id;}
  catch(e){say("Etikett-Nummer konnte nicht gespeichert werden, das Etikett kommt ohne QR-Code","warn");return "";}}
const slQr=id=>id?slBase()+"/app/?rolle="+encodeURIComponent(id):"";
function slZeichenOpt(x,id,skala){return {format:SL.fmt,slots:SL.slots,rgb:"text",eigene:"",hochkant:SL.hoch,rest:slRest(x.d),id,qr:slQr(id),leerStandard:250,skala};}
async function slWaehlen(uid){
  const x=SL.items.find(y=>y.it.uid===uid);if(!x)return;SL.uid=uid;S.mode="sl";slListe();
  x.id=await slIdSichern(x);await slVorschau();}
async function slVorschau(){const x=slGewaehlt();if(!x||S.mode!=="sl")return;const n=++SL.lauf;
  const c=document.createElement("canvas");
  try{const r=await Etikett.zeichnen(c,slSorte(x),slZeichenOpt(x,x.id||"",3));if(n!==SL.lauf)return;SL.vor=c;
    $("slNote").textContent=r&&r.weg&&r.weg.length?`Passt nicht mehr drauf: ${r.weg.join(", ")}`:`QR-Code öffnet ${x.id||"–"} in SchichtLohn.`;}
  catch(e){say("SchichtLohn-Etikett konnte nicht gezeichnet werden: "+e.message,"err");return;}
  render();}
function slMasse(){const f=Etikett.formatVon(SL.fmt)||Etikett.FORMATE.classic;return SL.hoch&&f.b>f.h?{b:f.h,h:f.b,f}:{b:f.b,h:f.h,f};}
function slRender(){
  const cv=$("cv"),m0=slMasse();
  const m=SL.vor?{b:+(SL.vor.width/24).toFixed(1),h:+(SL.vor.height/24).toFixed(1),f:m0.f}:m0;
  const stageW=Math.min(cv.parentElement.clientWidth-36,900);viewK=Math.max(2,Math.min(22,stageW/m.b,maxH()/m.h));
  const dpr=window.devicePixelRatio||1,W=m.b*viewK,H=m.h*viewK;
  cv.width=Math.round(W*dpr);cv.height=Math.round(H*dpr);cv.style.width=W+"px";cv.style.height=H+"px";
  const ctx=cv.getContext("2d");ctx.setTransform(dpr,0,0,dpr,0,0);ctx.fillStyle="#fff";ctx.fillRect(0,0,W,H);
  if(SL.vor){ctx.imageSmoothingEnabled=true;ctx.drawImage(SL.vor,0,0,W,H);}
  const p=PRINTERS[S.printer],x=slGewaehlt();
  $("ruler").textContent=`${m.f.name} · ${m.b} × ${m.h} mm`;
  $("meta").innerHTML=`<span class="slmode">SchichtLohn</span> · ${esc(x?x.it.summary:"")} · ${p.name}, ${p.dpi} dpi`;
}
async function slDruckCanvas(dpi){const x=slGewaehlt();if(!x)throw new Error("Keine Sorte gewählt");
  const c=document.createElement("canvas");
  await Etikett.zeichnen(c,slSorte(x),slZeichenOpt(x,x.id||"",dpi/203.2));
  const ctx=c.getContext("2d");const d=ctx.getImageData(0,0,c.width,c.height),px=d.data;
  for(let i=0;i<px.length;i+=4){const a=px[i+3]/255;const l=(0.299*px[i]+0.587*px[i+1]+0.114*px[i+2])*a+255*(1-a);const v=l<140?0:255;px[i]=px[i+1]=px[i+2]=v;px[i+3]=255;}
  ctx.putImageData(d,0,0);
  if(c.dataset.drehen!=="1")return c;
  const g=document.createElement("canvas");g.width=c.height;g.height=c.width;const gx=g.getContext("2d");
  gx.fillStyle="#fff";gx.fillRect(0,0,g.width,g.height);gx.translate(g.width,0);gx.rotate(Math.PI/2);gx.drawImage(c,0,0);return g;}
function slFreiModus(){if(S.mode!=="sl")return;S.mode="frei";SL.uid="";slListe();render();}
async function slLogosHolen(){
  const marken=[...new Set(SL.items.map(x=>x.d.hersteller).filter(Boolean))];let neu=0,fehlt=[];
  say(`Hole Logos für ${marken.length} Hersteller …`,"");
  for(const m of marken){let ok=false;
    for(const {u} of LAGER.logoUrls(m)){
      try{const im=new Image();im.crossOrigin="anonymous";im.src=u;await im.decode();
        const s=Math.min(1,800/Math.max(im.naturalWidth,im.naturalHeight)),c=document.createElement("canvas");
        c.width=Math.max(1,Math.round(im.naturalWidth*s));c.height=Math.max(1,Math.round(im.naturalHeight*s));c.getContext("2d").drawImage(im,0,0,c.width,c.height);
        const src=c.toDataURL("image/png");
        if(!LOGOS.some(L=>L.src===src||L.name===m)){const o=new Image();o.src=src;imgCache.set(src,o);
          LOGOS.push({id:Date.now().toString(36)+Math.random().toString(36).slice(2,6),name:m,src,ratio:c.height/c.width});neu++;}
        ok=true;break;
      }catch(e){}
    }
    if(!ok)fehlt.push(m);
  }
  if(neu&&!saveLogos()){LOGOS.splice(LOGOS.length-neu,neu);renderLogos();return;}
  renderLogos();
  say(`${neu} Logos übernommen`+(fehlt.length?` · ohne Logo: ${fehlt.join(", ")}`:""),fehlt.length?"warn":"ok");
}
$("slLoad").addEventListener("click",slLaden);
$("slFrei").addEventListener("click",slFreiModus);
$("slLogos").addEventListener("click",slLogosHolen);
$("slList").addEventListener("click",ev=>{const b=ev.target.closest("[data-sl]");if(b)slWaehlen(b.dataset.sl);});
$("slFmt").addEventListener("click",ev=>{const b=ev.target.closest("[data-slf]");if(!b)return;SL.fmt=b.dataset.slf;slFormate();slSlotsZeichnen();slOptSave();slVorschau();});
$("slQ").addEventListener("input",ev=>{SL.q=ev.target.value;slListe();});
$("slHoch").addEventListener("change",ev=>{SL.hoch=ev.target.checked;slOptSave();slVorschau();});
$("slSlots").addEventListener("change",ev=>{const t=ev.target;if(t.dataset.slot===undefined)return;SL.slots[+t.dataset.slot]=t.value;slOptSave();slVorschau();});
$("slUrl").addEventListener("keydown",ev=>{if(ev.key==="Enter"){ev.preventDefault();slLaden();}});
document.addEventListener("click",ev=>{if(S.mode==="sl"&&ev.target.closest("#els,.add,#sizes,#loadDesign,#logos .logo:not(.up),#motive .logo"))slFreiModus();},true);
(function(){const o=slOpt();$("slUrl").value=o.url||slStandardUrl();if(o.fmt)SL.fmt=o.fmt;SL.hoch=!!o.hoch;if(Array.isArray(o.slots))SL.slots=o.slots;})();
loadLogos();renderLogos();
try{const d=JSON.parse(localStorage.getItem("etikettwerk.zuletzt")||"null");if(d&&d.els)restore(d);else throw 0;}
catch(e){setEls(tpl("box"));renderPrinters();renderSizes();renderEls();render();}
noteBt();
try{S.weg=localStorage.getItem("etikettwerk.weg")||"";}catch(e){}
renderWeg();haLaden();
new ResizeObserver(()=>render()).observe($("cv").parentElement);
// Die Druckschrift kommt in der Oberfläche nicht mehr vor, also ausdrücklich laden – sonst druckt das Etikett in Ersatzschrift
if(document.fonts)Promise.all(['400 20px "IBM Plex Sans"','600 20px "IBM Plex Sans"'].map(f=>document.fonts.load(f))).catch(()=>{}).then(render);
</script>
<script id="gw-reiter">
// Reiter fürs Handy: je Gruppe ein Reiter, genau eine Gruppe ist offen. Am Mac bleibt die Klappliste.
// Gruppen dürfen jederzeit neu gezeichnet werden (Gridwerk, Lichtwerk, Backwerk), die Reiter ziehen nach.
(() => {
  const app = document.querySelector('.app'), klein = matchMedia('(max-width:820px)');
  const karte = [...app.querySelectorAll('.tafel>.karte')].find((k) => k.querySelector('.zu'));
  if (!karte) return;
  const band = document.createElement('div');
  let gewaehlt = null, bild = '', versuch = null;
  app.classList.add('modern'); karte.classList.add('mitreitern');
  band.className = 'reiterband'; band.setAttribute('role', 'tablist'); band.setAttribute('aria-label', 'Einstellungen');
  karte.before(band);
  const schluessel = (b) => b.dataset.gruppe || b.getAttribute('aria-controls');
  const offen = (b) => b.getAttribute('aria-expanded') === 'true';
  // Gruppen mit data-reiter gehören zu einem Bereich (Konturwerk: Foto, Layout) und zeigen sich nur dort
  const sichtbar = (b) => { if (klein.matches && b.dataset.reiter && app.dataset.bereich && b.dataset.reiter !== app.dataset.bereich) return false; for (let e = b.closest('.gruppe'); e && e !== karte; e = e.parentElement) if (e.hidden || getComputedStyle(e).display === 'none') return false; return true; };
  const gruppen = () => [...karte.querySelectorAll('.zu')].filter(sichtbar);
  function zeigen() {
    const g = gruppen(), neu = g.map((b) => schluessel(b) + '|' + b.querySelector('span').textContent).join('\n');
    band.hidden = karte.hidden || !g.length;
    if (neu !== bild) {
      const fokus = band.contains(document.activeElement); bild = neu;
      band.replaceChildren(...g.map((b) => {
        const k = document.createElement('button'); k.type = 'button'; k.setAttribute('role', 'tab');
        k.textContent = b.querySelector('span').textContent; k.dataset.k = schluessel(b);
        k.addEventListener('click', () => waehle(k.dataset.k)); return k;
      }));
      if (fokus) { const k = [...band.children].find((x) => x.dataset.k === gewaehlt); if (k) k.focus(); }
    }
    g.forEach((b, i) => {
      const k = band.children[i], an = offen(b), em = b.querySelector('em'), warn = !!em && em.classList.contains('warn');
      k.setAttribute('aria-selected', String(an)); k.tabIndex = an ? 0 : -1; k.setAttribute('aria-controls', b.getAttribute('aria-controls'));
      k.classList.toggle('warn', warn); k.title = warn ? em.textContent : '';
      if (an) { gewaehlt = schluessel(b); versuch = null; }
    });
    // Am Handy ist immer eine Gruppe offen, auch nach dem Neuzeichnen oder Wechsel des Bereichs
    if (klein.matches && g.length && !g.some(offen)) {
      const ziel = g.find((b) => schluessel(b) === gewaehlt) || g[0];
      if (versuch !== schluessel(ziel)) { versuch = schluessel(ziel); ziel.click(); }
    }
  }
  function waehle(k) {
    const b = gruppen().find((x) => schluessel(x) === k);
    if (b && !offen(b)) b.click();
    zeigen(); karte.scrollTop = 0;
    const r = [...band.children].find((x) => x.dataset.k === k);
    if (r) band.scrollTo({ left: r.offsetLeft - band.offsetLeft - (band.clientWidth - r.offsetWidth) / 2, behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' });
  }
  band.addEventListener('keydown', (e) => {
    const l = [...band.children], i = l.indexOf(document.activeElement), n = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: l.length - 1 }[e.key];
    if (i < 0 || n === undefined) return;
    e.preventDefault(); const k = l[(n + l.length) % l.length].dataset.k; waehle(k);
    const r = [...band.children].find((x) => x.dataset.k === k); if (r) r.focus();
  });
  new MutationObserver(zeigen).observe(karte, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['class', 'hidden', 'style', 'aria-expanded'] });
  new MutationObserver(zeigen).observe(app, { attributes: true, attributeFilter: ['data-bereich'] });
  // data-handy="id": am Handy sitzt das Element dort, am Mac an seinem alten Platz
  const umzug = [...app.querySelectorAll('[data-handy]')].map((e) => { const m = document.createComment(''); e.before(m); return [e, m, document.getElementById(e.dataset.handy)]; });
  const umziehen = () => umzug.forEach(([e, m, ziel]) => { if (klein.matches) ziel.append(e); else m.after(e); });
  klein.addEventListener('change', () => { umziehen(); zeigen(); }); umziehen(); zeigen();
})();

</script>

@@*/}
const ETW_T=etikettwerkQuelle.toString(),ETW_H=ETW_T.slice(ETW_T.indexOf("/*@@")+5,ETW_T.lastIndexOf("@@*/"));
class EtikettwerkCard extends HTMLElement{
  setConfig(c){this._c=c||{};}
  set hass(h){if(this._f)return;
    const s=this.shadowRoot||this.attachShadow({mode:"open"});
    const st=document.createElement("style");
    st.textContent=":host{display:block}iframe{display:block;width:100%;height:calc(100vh - var(--header-height,56px) - 16px);min-height:640px;border:0;border-radius:var(--ha-card-border-radius,12px);background:transparent}";
    const f=document.createElement("iframe");f.setAttribute("allow","bluetooth; clipboard-write");f.title="Etikettwerk";
    f.srcdoc='<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+ETW_H+'</body></html>';
    s.append(st,f);this._f=f;}
  getCardSize(){return 12;}
  getGridOptions(){return {columns:"full",rows:"auto"};}
}
if(!customElements.get("etikettwerk-card"))customElements.define("etikettwerk-card",EtikettwerkCard);
window.customCards=window.customCards||[];
if(!window.customCards.some(c=>c.type==="etikettwerk-card"))window.customCards.push({type:"etikettwerk-card",name:"Etikettwerk",description:"Etiketten für Phomemo M110, M220 und M20 Pro, mit SchichtLohn-Spulenetiketten"});
