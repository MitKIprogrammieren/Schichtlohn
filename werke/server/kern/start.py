"""Startet Schaltwerk mit Proxmox- und Netz-Erweiterung. Schlägt eine Erweiterung fehl, läuft Schaltwerk trotzdem."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime

sys.path.insert(0, "/app")

# ------------------------------------------------------------------ Netz (Headscale)
NETZ_CONTAINER = os.environ.get("NETZ_CONTAINER", "headscale")
NETZ_URL = os.environ.get("NETZ_URL", "http://192.168.1.30:8097").rstrip("/")
NETZ_BENUTZER = os.environ.get("NETZ_BENUTZER", "benny")
ROUTE_OK = re.compile(r"^[0-9a-fA-F:.]+/\d{1,3}\Z")
GNAME_OK = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}\Z")


def hs(*args, timeout=30):
    r = subprocess.run(["docker", "exec", NETZ_CONTAINER, "headscale", *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-400:] or "headscale-Fehler")
    return r.stdout


def hs_json(*args):
    out = hs(*args, "-o", "json").strip()
    if not out:
        return []
    i = min([p for p in (out.find("["), out.find("{")) if p >= 0] or [0])
    return json.loads(out[i:])


def _g(d, *keys, default=None):
    for k in keys:
        v = d.get(k) if isinstance(d, dict) else None
        if v not in (None, ""):
            return v
    return default


def _zeit(v):
    if isinstance(v, dict):
        return int(v.get("seconds") or 0)
    if isinstance(v, str) and v:
        s = re.sub(r"(\.\d{1,6})\d*", r"\1", v.replace("Z", "+00:00"))
        try:
            return int(datetime.fromisoformat(s).timestamp())
        except Exception:
            return 0
    return 0


def netz_laeuft():
    r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", NETZ_CONTAINER],
                       capture_output=True, text=True, timeout=15)
    return r.returncode == 0 and r.stdout.strip() == "true"


def netz_benutzer():
    out = []
    for u in hs_json("users", "list") or []:
        out.append({"id": int(_g(u, "id", default=0)), "name": _g(u, "name", "display_name", "displayName", default="")})
    return out


def netz_geraete():
    out = []
    for n in hs_json("nodes", "list") or []:
        user = n.get("user") or {}
        out.append({
            "id": int(_g(n, "id", default=0)),
            "name": _g(n, "given_name", "givenName", "name", default="?"),
            "host": _g(n, "name", default=""),
            "benutzer": _g(user, "name", "display_name", "displayName", default=""),
            "ips": _g(n, "ip_addresses", "ipAddresses", default=[]),
            "online": bool(n.get("online")),
            "zuletzt": _zeit(_g(n, "last_seen", "lastSeen")),
            "routen_verfuegbar": _g(n, "available_routes", "availableRoutes", default=[]),
            "routen_frei": _g(n, "approved_routes", "approvedRoutes", default=[]),
            "ablauf": _zeit(n.get("expiry")),
        })
    out.sort(key=lambda x: (not x["online"], x["name"]))
    return out


def netz_uebersicht():
    erg = {"url": NETZ_URL, "laeuft": False, "version": "", "geraete": [], "benutzer": [], "fehler": "", "jetzt": int(time.time())}
    try:
        erg["laeuft"] = netz_laeuft()
        if not erg["laeuft"]:
            erg["fehler"] = "Container " + NETZ_CONTAINER + " läuft nicht"
            return erg
        try:
            erg["version"] = hs("version").strip().splitlines()[0].replace("headscale version", "").strip()[:40]
        except Exception:
            pass
        erg["geraete"] = netz_geraete()
        erg["benutzer"] = netz_benutzer()
    except Exception as e:
        erg["fehler"] = str(e)
    return erg


def netz_schluessel(stunden=1, mehrfach=False, benutzer=""):
    stunden = max(1, min(int(stunden or 1), 24 * 90))
    name = (benutzer or NETZ_BENUTZER).strip()
    liste = netz_benutzer()
    u = next((x for x in liste if x["name"] == name), None)
    if not u:
        hs("users", "create", name)
        u = next((x for x in netz_benutzer() if x["name"] == name), None)
    if not u:
        raise RuntimeError("Benutzer " + name + " konnte nicht angelegt werden")
    args = ["preauthkeys", "create", "--user", str(u["id"]), "--expiration", str(stunden) + "h"]
    if mehrfach:
        args.append("--reusable")
    k = hs_json(*args)
    if isinstance(k, list):
        k = k[0] if k else {}
    key = _g(k, "key", default="")
    if not key:
        raise RuntimeError("Kein Schlüssel erhalten")
    return {"schluessel": key, "benutzer": name, "gueltig_h": stunden, "mehrfach": bool(mehrfach),
            "befehl": "tailscale up --login-server " + NETZ_URL + " --authkey " + key, "server": NETZ_URL}


def netz_aktion(gid, was, wert=None):
    gid = str(int(gid))
    if was == "umbenennen":
        name = str(wert or "").strip().lower()
        if not GNAME_OK.match(name):
            raise RuntimeError("Name: nur Kleinbuchstaben, Ziffern und -")
        hs("nodes", "rename", "-i", gid, name)
        return {"ok": True, "text": "Umbenannt in " + name}
    if was == "entfernen":
        hs("nodes", "delete", "-i", gid, "--force")
        return {"ok": True, "text": "Gerät entfernt"}
    if was == "abmelden":
        hs("nodes", "expire", "-i", gid)
        return {"ok": True, "text": "Gerät abgemeldet, es muss sich neu anmelden"}
    if was == "routen":
        routen = wert if isinstance(wert, list) else [r.strip() for r in str(wert or "").split(",") if r.strip()]
        for r in routen:
            if not ROUTE_OK.match(r):
                raise RuntimeError("Ungültige Route: " + r)
        hs("nodes", "approve-routes", "-i", gid, "-r", ",".join(routen))
        return {"ok": True, "text": "Routen freigegeben: " + (", ".join(routen) or "keine")}
    raise RuntimeError("aktion: umbenennen, entfernen, abmelden oder routen")


NETZ_HTML = r"""<style>
.nz-karte{background:var(--glass);border:1px solid var(--line);border-radius:var(--r)}
.nz-held{display:flex;align-items:center;gap:16px;padding:16px;margin-bottom:18px}
.nz-held .t{font:600 17px/1.2 var(--f-display)}
.nz-held .s{font-size:13px;color:var(--fg-2);margin-top:2px}
.nz-chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.nz-chip{font-size:11.5px;padding:2px 9px;border-radius:20px;background:rgba(255,255,255,.06);color:var(--fg-2);font-family:var(--f-mono)}
.nz-chip.an{background:var(--accent-soft);color:var(--accent)}
.nz-chip.warn{background:rgba(242,184,75,.13);color:var(--warn);font-family:var(--f-body)}
.nz-liste{overflow:hidden;margin-bottom:18px}
.nz-zeile{display:flex;align-items:center;gap:12px;padding:12px 14px;width:100%;background:none;border:0;border-bottom:1px solid var(--line);color:inherit;text-align:left;cursor:pointer;font:inherit;border-radius:0}
.nz-zeile:hover{background:var(--glass-2)}
.nz-liste>div:last-child .nz-zeile{border-bottom:0}
.nz-ic{width:40px;height:40px;border-radius:11px;display:grid;place-items:center;flex:none;background:var(--accent-soft);color:var(--accent)}
.nz-ic.aus{background:rgba(255,255,255,.05);color:var(--fg-3)}
.nz-n{font-weight:500}
.nz-m{font:12px var(--f-mono);color:var(--fg-3)}
.nz-zu{color:var(--fg-3);transition:transform .2s}
.nz-zu.auf{transform:rotate(90deg)}
.nz-detail{padding:4px 14px 14px 66px;border-bottom:1px solid var(--line);font-size:13px;color:var(--fg-2)}
.nz-detail .kv{display:grid;grid-template-columns:110px 1fr;gap:4px 10px;margin-bottom:12px}
.nz-detail .kv span:nth-child(odd){color:var(--fg-3)}
.nz-detail .kv span:nth-child(even){font-family:var(--f-mono);font-size:12px;word-break:break-all}
.nz-k{display:flex;gap:8px;flex-wrap:wrap}
.nz-neu{border:1px dashed rgba(63,212,127,.35);border-radius:var(--r);padding:18px;text-align:center}
.nz-neu .nz-ic{margin:0 auto 10px}
.nz-neu .t{font:600 15px var(--f-display)}
.nz-neu .s{font-size:13px;color:var(--fg-2);margin:3px 0 12px}
.nz-code{display:flex;align-items:center;gap:8px;background:rgba(0,0,0,.35);border:1px solid var(--line);border-radius:var(--r-s);padding:9px 10px;margin-top:10px;text-align:left}
.nz-code code{flex:1;font:12px/1.45 var(--f-mono);color:var(--fg-2);word-break:break-all}
.nz-code button{flex:none;padding:6px 9px}
.nz-hinweis{font-size:12px;color:var(--fg-3);margin-top:8px}
.nz-fehler{padding:14px;margin-bottom:18px;color:var(--bad)}
</style>
<script>
(function(){
var NZ={d:null,key:null,offen:null,fehler:"",laedt:false,mehrfach:false};
function e(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})}
var SV={
laptop:'<path d="M4 6a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v9H4z"/><path d="M2 18h20"/>',
server:'<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5v.01M7 16.5v.01"/>',
phone:'<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 17h2"/>',
plus:'<path d="M12 5v14M5 12h14"/>',
key:'<circle cx="8" cy="15" r="4"/><path d="M10.8 12.2L19 4M16 7l2 2M14 9l2 2"/>',
copy:'<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
chev:'<path d="M9 6l6 6-6 6"/>',
netz:'<circle cx="12" cy="12" r="2.5"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="12" cy="20" r="2"/><path d="M6.5 6.5l3.7 3.7M17.5 6.5l-3.7 3.7M12 14.5V18"/>'};
function sv(n,w){return '<svg viewBox="0 0 24 24" width="'+w+'" height="'+w+'" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+SV[n]+'</svg>'}
function art(g){var t=(g.name+" "+g.host).toLowerCase();if(/iphone|ipad|android|pixel|galaxy|handy|phone/.test(t))return "phone";if(/mac|book|laptop|notebook|imac|thinkpad/.test(t))return "laptop";return "server"}
function vor(ts){if(!ts||ts<1000000000)return "nie";var s=Math.max(0,Math.floor(Date.now()/1000-ts));if(s<60)return "gerade";if(s<3600)return "vor "+Math.floor(s/60)+" Min.";if(s<86400)return "vor "+Math.floor(s/3600)+" Std.";return "vor "+Math.floor(s/86400)+" T."}
function kopieren(t){var ok=function(){toast("Kopiert")};if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(ok,function(){alt(t)})}else alt(t);
 function alt(x){var a=document.createElement("textarea");a.value=x;a.style.position="fixed";a.style.opacity="0";document.body.appendChild(a);a.select();try{document.execCommand("copy");ok()}catch(err){toast("Kopieren ging nicht")}a.remove()}}
reiter=function(){var r=[["uebersicht","Übersicht"],["stacks","Stacks"],["netz","Netz"]];return '<div class="reiter">'+r.map(function(x){return '<button class="'+(ansicht===x[0]?"on":"")+'" onclick="zeige(\''+x[0]+'\')">'+x[1]+'</button>'}).join("")+'</div>'};
var altZeige=zeige;
zeige=function(a){if(a==="netz"){if(ansicht==="netz")return;if(ansicht==="stacks"&&geaendert()&&!confirm("Ungespeicherte Änderungen verwerfen?"))return;ansicht="netz";netzZeichnen();netzLaden();return}
 if(ansicht==="netz")ansicht="_";altZeige(a)};
function netzLaden(){if(NZ.laedt)return;NZ.laedt=true;api("GET","/api/netz").then(function(d){NZ.d=d;NZ.fehler=""}).catch(function(err){if(err.message!=="anmelden")NZ.fehler=err.message}).then(function(){NZ.laedt=false;if(ansicht==="netz")netzZeichnen()})}
function ringSvg(on,ges){var r=26,u=2*Math.PI*r,d=ges?Math.max(.5,on/ges*u):0;return '<svg width="68" height="68" viewBox="0 0 68 68" aria-hidden="true"><circle cx="34" cy="34" r="'+r+'" fill="none" stroke="var(--track)" stroke-width="7"/>'+(ges?'<circle cx="34" cy="34" r="'+r+'" fill="none" stroke="var(--accent)" stroke-width="7" stroke-linecap="round" stroke-dasharray="'+d+' '+u+'" transform="rotate(-90 34 34)"/>':'')+'<text x="34" y="39" text-anchor="middle" fill="var(--fg)" style="font:600 15px var(--f-display)">'+on+'/'+ges+'</text></svg>'}
function zeile(g){var auf=NZ.offen===g.id,a=art(g);
 var h='<div><button class="nz-zeile" data-nz="'+g.id+'"><div class="nz-ic'+(g.online?"":" aus")+'">'+sv(a,20)+'</div><div style="flex:1;min-width:0"><div class="nz-n"'+(g.online?"":' style="color:var(--fg-2)"')+'>'+e(g.name)+'</div><div class="nz-m">'+e((g.ips||[])[0]||"")+((g.routen_frei||[]).length?" · Subnetz":"")+'</div></div>'
 +(g.online?'<span class="pill">online</span>':'<span class="nz-chip" style="font-family:var(--f-body)">'+vor(g.zuletzt)+'</span>')+'<span class="nz-zu'+(auf?" auf":"")+'">'+sv("chev",18)+'</span></button>';
 if(auf){var frei=g.routen_frei||[],verf=g.routen_verfuegbar||[],offenR=verf.filter(function(r){return frei.indexOf(r)<0});
  h+='<div class="nz-detail"><div class="kv"><span>Adressen</span><span>'+e((g.ips||[]).join(", ")||"–")+'</span><span>Benutzer</span><span>'+e(g.benutzer||"–")+'</span><span>Rechnername</span><span>'+e(g.host||"–")+'</span><span>Zuletzt</span><span>'+(g.online?"jetzt online":vor(g.zuletzt))+'</span>'
  +(verf.length?'<span>Routen</span><span>'+verf.map(function(r){return e(r)+(frei.indexOf(r)>=0?" ✓":" (wartet)")}).join("<br>")+'</span>':'')+'</div><div class="nz-k">'
  +(offenR.length?'<button class="btn prim" data-nza="routen" data-id="'+g.id+'" data-w="'+e(frei.concat(offenR).join(","))+'">Routen freigeben</button>':'')
  +'<button data-nza="umbenennen" data-id="'+g.id+'" data-w="'+e(g.name)+'">Umbenennen</button><button data-nza="abmelden" data-id="'+g.id+'">Abmelden</button><button class="gefahr" data-nza="entfernen" data-id="'+g.id+'" data-w="'+e(g.name)+'">Entfernen</button></div></div>'}
 return h+'</div>'}
function netzZeichnen(){var kopf=app.querySelector("header"),d=NZ.d,h="";
 if(!d){h='<div class="nz-karte nz-held"><div class="s">'+(NZ.fehler?e(NZ.fehler):"lädt …")+'</div></div>'}
 else{var g=d.geraete||[],on=g.filter(function(x){return x.online}).length,heim=/^http:\/\//.test(d.url||"");
  h='<div class="nz-karte nz-held">'+ringSvg(on,g.length)+'<div style="flex:1;min-width:0"><div class="t">Dein Netz</div><div class="s">'+(d.laeuft?on+" von "+g.length+" Geräten online · Headscale "+e(d.version):"Headscale läuft nicht")+'</div><div class="nz-chips"><span class="nz-chip">'+e((d.url||"").replace(/^https?:\/\//,""))+'</span>'+(heim?'<span class="nz-chip warn">nur Heimnetz</span>':'<span class="nz-chip an">von überall</span>')+'</div></div></div>';
  if(d.fehler||NZ.fehler)h+='<div class="nz-karte nz-fehler">'+e(d.fehler||NZ.fehler)+'</div>';
  h+='<h2><span>Geräte</span><span>'+g.length+'</span></h2>';
  h+=g.length?'<div class="nz-karte nz-liste">'+g.map(zeile).join("")+'</div>':'<div class="nz-karte" style="padding:16px;margin-bottom:18px;color:var(--fg-2);font-size:13px">Noch keine Geräte. Erzeuge unten einen Schlüssel und melde das erste Gerät an.</div>';
  h+='<div class="nz-neu"><div class="nz-ic">'+sv("plus",20)+'</div><div class="t">Gerät hinzufügen</div><div class="s">Schlüssel erzeugen, kopieren, im Gerät einfügen</div>'
  +'<div style="display:flex;gap:8px;justify-content:center;align-items:center;flex-wrap:wrap"><button class="btn prim" id="nz-key" '+(NZ.keyLaeuft?"disabled":"")+'>'+sv("key",16)+' Schlüssel erzeugen</button><label style="font-size:12.5px;color:var(--fg-2);display:flex;gap:6px;align-items:center"><input type="checkbox" id="nz-mehr" '+(NZ.mehrfach?"checked":"")+'> mehrfach, 24 Std.</label></div>';
  if(NZ.key){var k=NZ.key;h+='<div class="nz-code"><code>'+e(k.schluessel)+'</code><button data-kopie="s" aria-label="Schlüssel kopieren">'+sv("copy",16)+'</button></div>'
   +'<div class="nz-code"><code>'+e(k.befehl)+'</code><button data-kopie="b" aria-label="Befehl kopieren">'+sv("copy",16)+'</button></div>'
   +'<div class="nz-hinweis">'+(k.mehrfach?"Mehrfach nutzbar":"Einmal nutzbar")+' · '+k.gueltig_h+' Std. gültig · in der Tailscale-App als Server eintragen: '+e(k.server)+'</div>'}
  h+='</div>'}
 app.innerHTML=(kopf?kopf.outerHTML:"")+reiter()+h+'<div class="sub" style="margin-top:26px;text-align:center">'+e(document.title||"")+' · Netz</div>';
 app.querySelectorAll("[data-nz]").forEach(function(b){b.onclick=function(){var id=+b.dataset.nz;NZ.offen=NZ.offen===id?null:id;netzZeichnen()}});
 app.querySelectorAll("[data-nza]").forEach(function(b){b.onclick=function(){geraetAktion(b.dataset.nza,b.dataset.id,b.dataset.w)}});
 var kb=app.querySelector("#nz-key");if(kb)kb.onclick=schluessel;
 var mh=app.querySelector("#nz-mehr");if(mh)mh.onchange=function(){NZ.mehrfach=mh.checked};
 app.querySelectorAll("[data-kopie]").forEach(function(b){b.onclick=function(){kopieren(b.dataset.kopie==="s"?NZ.key.schluessel:NZ.key.befehl)}})}
function schluessel(){NZ.keyLaeuft=true;netzZeichnen();api("POST","/api/netz/schluessel",{stunden:NZ.mehrfach?24:1,mehrfach:NZ.mehrfach}).then(function(k){NZ.key=k;toast("Schlüssel erzeugt")}).catch(function(err){toast(err.message)}).then(function(){NZ.keyLaeuft=false;netzZeichnen();netzLaden()})}
function geraetAktion(was,id,w){var wert=w;
 if(was==="umbenennen"){wert=prompt("Neuer Name (Kleinbuchstaben, Ziffern, -)",w||"");if(!wert)return}
 if(was==="entfernen"&&!confirm((w||"Gerät")+" wirklich entfernen? Es muss sich danach neu anmelden."))return;
 if(was==="abmelden"&&!confirm("Gerät abmelden? Es muss sich danach neu anmelden."))return;
 if(was==="routen")wert=(w||"").split(",").filter(Boolean);
 api("POST","/api/netz/geraet/"+encodeURIComponent(id)+"/"+was,{wert:wert}).then(function(j){toast(j.text||"Fertig");if(was==="entfernen")NZ.offen=null}).catch(function(err){toast(err.message)}).then(netzLaden)}
setInterval(function(){if(ansicht==="netz"&&!document.hidden)netzLaden()},8000);
var alt=document.querySelector(".reiter");if(alt&&ansicht!=="stacks"&&daten)zeichnen();
})();
</script>"""


def netz_erweitern(sw):
    H = sw.Handler
    alt_get, alt_post = H.do_GET, H.do_POST

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/netz":
            if not self._angemeldet():
                return self._antwort(401, {"fehler": "anmelden"})
            try:
                return self._antwort(200, netz_uebersicht())
            except Exception as e:
                return self._antwort(500, {"fehler": str(e)})
        return alt_get(self)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not u.path.startswith("/api/netz/"):
            return alt_post(self)
        laenge = int(self.headers.get("Content-Length") or 0)
        roh = self.rfile.read(laenge) if laenge else b"{}"
        try:
            daten = json.loads(roh or b"{}")
        except Exception:
            daten = {}
        if not isinstance(daten, dict):
            daten = {}
        if not self._angemeldet():
            return self._antwort(401, {"fehler": "anmelden"})
        teile = u.path.strip("/").split("/")
        try:
            if teile == ["api", "netz", "schluessel"]:
                return self._antwort(200, netz_schluessel(daten.get("stunden", 1), bool(daten.get("mehrfach")), daten.get("benutzer", "")))
            if len(teile) == 5 and teile[2] == "geraet":
                return self._antwort(200, netz_aktion(teile[3], teile[4], daten.get("wert")))
        except Exception as e:
            return self._antwort(400, {"fehler": str(e)})
        return self._antwort(404, {"fehler": "nicht gefunden"})

    H.do_GET, H.do_POST = do_GET, do_POST

    ende = "</script></body></html>"
    if ende in sw.SEITE:
        sw.SEITE = sw.SEITE.replace(ende, "</script>" + NETZ_HTML + "</body></html>")

    def _w_uebersicht(a):
        return netz_uebersicht()

    def _w_schluessel(a):
        return netz_schluessel(a.get("stunden", 1), bool(a.get("mehrfach")), a.get("benutzer", ""))

    def _w_geraet(a):
        return netz_aktion(a["id"], a["aktion"], a.get("wert"))

    neu = [
        ("netz_uebersicht", "Eigenes Tailscale-Netz (Headscale): Geräte mit IP, online, zuletzt gesehen, Routen; Benutzer und Server-Adresse.", {}, [], True, _w_uebersicht),
        ("netz_schluessel", "Anmeldeschlüssel (Pre-Auth-Key) für ein neues Gerät im Headscale-Netz erzeugen, inkl. fertigem tailscale-up-Befehl. Legt den Benutzer bei Bedarf an.",
         {"stunden": {"type": "integer", "description": "Gültigkeit, Standard 1"}, "mehrfach": {"type": "boolean", "description": "für mehrere Geräte nutzbar"},
          "benutzer": {"type": "string", "description": "Standard " + NETZ_BENUTZER}}, [], False, _w_schluessel),
        ("netz_geraet", "Gerät im Headscale-Netz umbenennen, abmelden, entfernen oder Subnetz-/Exit-Routen freigeben (wert = Liste der Routen, ersetzt die bisherigen).",
         {"id": {"type": "integer"}, "aktion": {"type": "string", "enum": ["umbenennen", "abmelden", "entfernen", "routen"]},
          "wert": {"description": "neuer Name bzw. Liste der Routen, z. B. [\"192.168.1.0/24\", \"0.0.0.0/0\", \"::/0\"]"}}, ["id", "aktion"], False, _w_geraet),
    ]
    sw.WERKZEUGE.extend(neu)
    sw.W_NACH_NAME.update({w[0]: w for w in neu})

    alt_mcp = sw.mcp_bearbeiten

    def mcp_neu(n):
        antw = alt_mcp(n)
        try:
            if isinstance(n, dict) and n.get("method") == "initialize" and antw and "result" in antw:
                antw["result"]["instructions"] += (" Eigenes Tailscale-Netz (Headscale, Container headscale): netz_uebersicht, netz_schluessel, netz_geraet. "
                                                   "Vor Entfernen oder Abmelden eines Geräts kurz nachfragen.")
        except Exception:
            pass
        return antw

    sw.mcp_bearbeiten = mcp_neu
    return len(neu)


# ------------------------------------------------------------------ Start
spec = importlib.util.spec_from_file_location("schaltwerk", "/app/schaltwerk.py")
sw = importlib.util.module_from_spec(spec)
sys.modules["schaltwerk"] = sw
spec.loader.exec_module(sw)

try:
    import pve_werkzeuge
    zusatz = "Proxmox-Werkzeuge: " + str(pve_werkzeuge.erweitern(sw))
except Exception as e:
    zusatz = "Proxmox-Werkzeuge NICHT geladen: " + repr(e)

try:
    zusatz += " · Netz: " + str(netz_erweitern(sw))
except Exception as e:
    zusatz += " · Netz NICHT geladen: " + repr(e)

# ------------------------------------------------------------------ Heimnetz ohne Passwort
# nginx (Werke) setzt X-Real-IP. Der Server ist nur über nginx erreichbar (kein eigener Port).
import ipaddress
HEIMNETZ = [ipaddress.ip_network(n.strip()) for n in os.environ.get("HEIMNETZ", "192.168.1.0/24").split(",") if n.strip()]
_alt_angemeldet = sw.Handler._angemeldet


def _angemeldet_heimnetz(self):
    ip = (self.headers.get("X-Real-IP") or "").strip()
    try:
        if ip and any(ipaddress.ip_address(ip) in n for n in HEIMNETZ):
            return True
    except ValueError:
        pass
    return _alt_angemeldet(self)


sw.Handler._angemeldet = _angemeldet_heimnetz

if not sw.PASSWORT:
    print("Hinweis: PASSWORT ist nicht gesetzt – Anmeldung nicht möglich.", flush=True)
threading.Thread(target=sw.update_pruefung, daemon=True).start()
print(sw.APP_NAME + " " + sw.VERSION + " · Port " + str(sw.PORT) + " · " + zusatz + " · Claude " + ("an" if sw.MCP_SCHLUESSEL else "aus"), flush=True)
sw.ThreadingHTTPServer(("0.0.0.0", sw.PORT), sw.Handler).serve_forever()
