import SwiftUI
import Charts

struct UebersichtView: View {
    @Environment(Dienst.self) private var dienst
    @State private var verlauf: [VerlaufPunkt] = []
    @State private var einstellungen = false

    var body: some View {
        Seite(titel: "Netzwerk") {
            kopf
            if let f = dienst.fehler {
                Karte { Label(f, systemImage: "exclamationmark.triangle").foregroundStyle(Color.slFehler).font(.footnote) }
            }
            if let u = dienst.uebersicht {
                adguardKarte(u.adguard)
                leitungKarte(u)
                verlaufKarte
                diensteKarte(u.dienste)
                if let w = u.netz.warnungen, !w.isEmpty { warnungenKarte(w) }
            } else if dienst.laedt {
                ProgressView().padding(40)
            }
        }
        .refreshable { await alles() }
        .task {
            await alles()
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(15))
                await alles()
            }
        }
        .sheet(isPresented: $einstellungen) { EinstellungenView() }
    }

    private func alles() async {
        await dienst.uebersichtLaden()
        if let v = try? await dienst.holen("/api/app/verlauf", VerlaufAntwort.self) { verlauf = v.verlauf }
    }

    private var kopf: some View {
        HStack {
            let ok = dienst.uebersicht?.wan.verbunden ?? false
            if dienst.uebersicht == nil {
                Plakette(text: dienst.verbunden, farbe: .slText3)
            } else {
                Plakette(text: ok ? "Internet da" : "Internet weg", farbe: ok ? .slAkzent : .slFehler)
            }
            Text("über \(dienst.verbunden)").font(.caption).foregroundStyle(Color.slText3)
            Spacer()
            Button { einstellungen = true } label: { Image(systemName: "gearshape") }
        }
        .padding(.top, 4)
    }

    // MARK: AdGuard

    private func adguardKarte(_ a: AdGuardStand) -> some View {
        Karte(titel: "AdGuard", symbol: "shield.lefthalf.filled") {
            if !a.ok {
                Text(a.fehler ?? "AdGuard nicht erreichbar").font(.footnote).foregroundStyle(Color.slFehler)
            } else {
                HStack {
                    if a.schutz == true {
                        Plakette(text: "Schutz an", farbe: .slAkzent)
                    } else if let p = a.pauseSek, p > 0 {
                        Plakette(text: "Pause noch \(F.dauer(p + 59))", farbe: .slWarnung)
                    } else {
                        Plakette(text: "Schutz aus", farbe: .slFehler)
                    }
                    Spacer()
                    if a.schutz == true {
                        Menu {
                            ForEach([1, 5, 10, 30, 60], id: \.self) { m in
                                Button("\(m) Minuten") { Task { await dienst.schutz(an: false, minuten: m) } }
                            }
                            Button("Ausschalten", role: .destructive) { Task { await dienst.schutz(an: false) } }
                        } label: {
                            Label("Pausieren", systemImage: "pause.circle").font(.footnote.weight(.semibold))
                        }
                    } else {
                        Button { Task { await dienst.schutz(an: true) } } label: {
                            Label("Einschalten", systemImage: "play.circle").font(.footnote.weight(.semibold))
                        }
                    }
                }
                HStack(spacing: 8) {
                    Kachel(titel: "Anfragen 24 h", wert: F.zahl(Double(a.anfragen ?? 0)))
                    Kachel(titel: "Blockiert", wert: F.zahl(a.prozent ?? 0, 1), einheit: "%", farbe: .slFehler)
                }
                HStack(spacing: 8) {
                    Kachel(titel: "Blockiert gesamt", wert: F.zahl(Double(a.blockiert ?? 0)))
                    Kachel(titel: "Antwortzeit", wert: F.zahl(a.antwortMs ?? 0, 1), einheit: "ms")
                }
                if let top = a.topBlockiert, !top.isEmpty {
                    Text("Am häufigsten blockiert").font(.caption).foregroundStyle(Color.slText2).padding(.top, 2)
                    let max = Double(top.first?.anzahl ?? 1)
                    ForEach(top.prefix(5)) { t in
                        VStack(alignment: .leading, spacing: 3) {
                            HStack {
                                Text(t.name).font(.footnote).lineLimit(1).truncationMode(.middle)
                                Spacer()
                                Text(F.zahl(Double(t.anzahl))).font(.footnote).monospacedDigit().foregroundStyle(Color.slText2)
                            }
                            GeometryReader { g in
                                Capsule().fill(Color.slFehler.opacity(0.7))
                                    .frame(width: Swift.max(4, g.size.width * Double(t.anzahl) / Swift.max(max, 1)))
                            }
                            .frame(height: 4)
                        }
                    }
                }
            }
        }
    }

    // MARK: Leitung / FritzBox

    private func leitungKarte(_ u: Uebersicht) -> some View {
        Karte(titel: "FritzBox und Leitung", symbol: "wifi.router") {
            let w = u.wan
            HStack(spacing: 8) {
                Kachel(titel: "Download jetzt", wert: F.mbit(w.down ?? u.netz.live?.down), einheit: "Mbit/s", farbe: .slBlau)
                Kachel(titel: "Upload jetzt", wert: F.mbit(w.up ?? u.netz.live?.up), einheit: "Mbit/s", farbe: .slAkzent)
            }
            HStack(spacing: 8) {
                Kachel(titel: "Geräte aktiv", wert: "\(u.fritz.aktiv ?? u.netz.online ?? 0)")
                Kachel(titel: "Heute", wert: F.bytes(u.netz.heute))
            }
            VStack(spacing: 6) {
                zeile("Verbindung", w.verbunden == true ? "verbunden" : (w.fehler ?? "getrennt"), farbe: w.verbunden == true ? .slAkzent : .slFehler)
                if let m = w.maxDown, m > 0 {
                    zeile("Leitung max.", "\(F.mbit(m)) / \(F.mbit(w.maxUp)) Mbit/s")
                }
                if let ip = w.ip, !ip.isEmpty { zeile("Öffentliche IP", ip) }
                if let s = w.onlineSek, s > 0 { zeile("Online seit", F.dauer(s)) }
                if let s = u.speedtest {
                    zeile("Letzter Speedtest", "\(F.mbit(s.down)) / \(F.mbit(s.up)) Mbit/s")
                }
                ForEach(u.fritz.wlan ?? []) { n in
                    zeile("WLAN \(n.band ?? "")", "\(n.ssid)\(n.an ? "" : " · aus")", farbe: n.an ? .slText : .slText3)
                }
            }
            .padding(.top, 2)
        }
    }

    private func zeile(_ l: String, _ r: String, farbe: Color = .slText) -> some View {
        HStack {
            Text(l).foregroundStyle(Color.slText2)
            Spacer()
            Text(r).foregroundStyle(farbe).lineLimit(1).truncationMode(.middle)
        }
        .font(.footnote)
    }

    // MARK: 24 h

    private var verlaufKarte: some View {
        Karte(titel: "Durchsatz 24 h", symbol: "chart.xyaxis.line") {
            if verlauf.isEmpty {
                Text("Noch keine Daten").font(.footnote).foregroundStyle(Color.slText3)
            } else {
                Chart {
                    ForEach(verlauf) { p in
                        AreaMark(x: .value("Zeit", Date(timeIntervalSince1970: p.ts)), y: .value("Mbit/s", p.down / 1e6))
                            .foregroundStyle(by: .value("Richtung", "Down"))
                            .opacity(0.35)
                        LineMark(x: .value("Zeit", Date(timeIntervalSince1970: p.ts)), y: .value("Mbit/s", p.up / 1e6))
                            .foregroundStyle(by: .value("Richtung", "Up"))
                    }
                }
                .chartForegroundStyleScale(["Down": Color.slBlau, "Up": Color.slAkzent])
                .chartXAxis { AxisMarks(values: .stride(by: .hour, count: 6)) { _ in AxisValueLabel(format: .dateTime.hour()) } }
                .frame(height: 140)
            }
        }
    }

    // MARK: Dienste

    private func diensteKarte(_ liste: [DienstEintrag]) -> some View {
        Karte(titel: "Geräte und Dienste", symbol: "server.rack") {
            ForEach(liste) { d in
                HStack(spacing: 10) {
                    Punkt(an: d.aus == true ? nil : d.online)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(d.name).font(.footnote.weight(.medium))
                        if let r = d.rolle, !r.isEmpty { Text(r).font(.caption2).foregroundStyle(Color.slText3).lineLimit(1) }
                    }
                    Spacer()
                    Text(d.ip.replacingOccurrences(of: "192.168.1.", with: ".")).font(.caption.monospaced()).foregroundStyle(Color.slText2)
                }
            }
        }
    }

    private func warnungenKarte(_ w: [Warnung]) -> some View {
        Karte(titel: "Warnungen", symbol: "bell.badge") {
            ForEach(w) { x in
                HStack(alignment: .top) {
                    Image(systemName: x.art == "neu" ? "plus.circle" : "exclamationmark.circle")
                        .foregroundStyle(x.art == "neu" ? Color.slBlau : Color.slWarnung)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(x.art == "neu" ? "Neues Gerät" : "Viel Datenverkehr").font(.footnote.weight(.medium))
                        Text(x.text ?? "").font(.caption).foregroundStyle(Color.slText2)
                    }
                    Spacer()
                    Text(F.zeit(Double(x.ts))).font(.caption2).foregroundStyle(Color.slText3)
                }
            }
        }
    }
}
