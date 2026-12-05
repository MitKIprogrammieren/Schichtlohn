import SwiftUI
import Charts

struct RatenPunkt: Identifiable {
    var zeit: Date
    var down: Double
    var up: Double
    var id: Date { zeit }
}

struct LiveView: View {
    @Environment(Dienst.self) private var dienst
    @State private var eintraege: [Anfrage] = []
    @State private var raten: [RatenPunkt] = []
    @State private var nurBlockiert = false
    @State private var pausiert = false
    @State private var suche = ""
    @State private var geraet = ""
    @State private var fehler: String?
    @State private var meldung: String?
    @State private var auswahl: Anfrage?

    private var gefiltert: [Anfrage] {
        eintraege.filter { e in
            (!nurBlockiert || e.blockiert) &&
            (geraet.isEmpty || e.geraet == geraet) &&
            (suche.isEmpty || e.domain.localizedCaseInsensitiveContains(suche) || e.geraet.localizedCaseInsensitiveContains(suche))
        }
    }

    private var geraeteNamen: [String] { Array(Set(eintraege.map(\.geraet))).sorted() }

    var body: some View {
        NavigationStack {
            List {
                Section { rateKarte }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets(top: 4, leading: 14, bottom: 4, trailing: 14))
                Section {
                    Picker("Ansicht", selection: $nurBlockiert) {
                        Text("Alle \(eintraege.count)").tag(false)
                        Text("Blockiert \(eintraege.filter(\.blockiert).count)").tag(true)
                    }
                    .pickerStyle(.segmented)
                    .listRowBackground(Color.clear)
                    if let f = fehler {
                        Label(f, systemImage: "exclamationmark.triangle").font(.footnote).foregroundStyle(Color.slFehler)
                            .listRowBackground(Color.slKarte)
                    }
                    if gefiltert.isEmpty {
                        Text(eintraege.isEmpty ? "Warte auf Anfragen …" : "Nichts passend").font(.footnote).foregroundStyle(Color.slText3)
                            .listRowBackground(Color.slKarte)
                    }
                    ForEach(gefiltert) { e in
                        zeile(e)
                            .listRowBackground(Color.slKarte)
                            .contentShape(Rectangle())
                            .onTapGesture { auswahl = e }
                            .swipeActions(edge: .trailing) {
                                if e.blockiert {
                                    Button { regel(e.domain, "freigeben") } label: { Label("Freigeben", systemImage: "checkmark.shield") }
                                        .tint(.slAkzent)
                                } else {
                                    Button { regel(e.domain, "blockieren") } label: { Label("Blockieren", systemImage: "hand.raised") }
                                        .tint(.slFehler)
                                }
                            }
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(Color.slHintergrund)
            .navigationTitle("Live")
            .searchable(text: $suche, prompt: "Domain oder Gerät")
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Menu {
                        Picker("Gerät", selection: $geraet) {
                            Text("Alle Geräte").tag("")
                            ForEach(geraeteNamen, id: \.self) { Text($0).tag($0) }
                        }
                    } label: {
                        Image(systemName: geraet.isEmpty ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill")
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { pausiert.toggle() } label: {
                        Image(systemName: pausiert ? "play.fill" : "pause.fill")
                    }
                }
            }
            .overlay(alignment: .bottom) {
                if let m = meldung {
                    Text(m).font(.footnote.weight(.semibold)).padding(.horizontal, 14).padding(.vertical, 9)
                        .background(Color.slSpur, in: Capsule()).padding(.bottom, 12)
                        .transition(.move(edge: .bottom).combined(with: .opacity))
                }
            }
            .sheet(item: $auswahl) { e in AnfrageDetail(anfrage: e) { a in regel(e.domain, a) } }
        }
        .task { await schleife() }
    }

    private var rateKarte: some View {
        Karte {
            HStack {
                Plakette(text: pausiert ? "pausiert" : "live", farbe: pausiert ? .slWarnung : .slAkzent)
                Spacer()
                Text("Internet über die FritzBox").font(.caption).foregroundStyle(Color.slText3)
            }
            HStack(spacing: 8) {
                Kachel(titel: "Download", wert: F.mbit(raten.last?.down), einheit: "Mbit/s", farbe: .slBlau)
                Kachel(titel: "Upload", wert: F.mbit(raten.last?.up), einheit: "Mbit/s", farbe: .slAkzent)
            }
            Chart(raten) { p in
                LineMark(x: .value("Zeit", p.zeit), y: .value("Mbit/s", p.down / 1e6))
                    .foregroundStyle(by: .value("Richtung", "Down"))
                    .interpolationMethod(.monotone)
                LineMark(x: .value("Zeit", p.zeit), y: .value("Mbit/s", p.up / 1e6))
                    .foregroundStyle(by: .value("Richtung", "Up"))
                    .interpolationMethod(.monotone)
            }
            .chartForegroundStyleScale(["Down": Color.slBlau, "Up": Color.slAkzent])
            .chartXAxis(.hidden)
            .chartLegend(.hidden)
            .frame(height: 70)
        }
    }

    private func zeile(_ e: Anfrage) -> some View {
        HStack(spacing: 10) {
            ZStack(alignment: .bottomTrailing) {
                Text(String(basis(e.domain).prefix(1)).uppercased())
                    .font(.subheadline.weight(.bold))
                    .frame(width: 32, height: 32)
                    .foregroundStyle(e.blockiert ? Color.slFehler : Color.slBlau)
                    .background((e.blockiert ? Color.slFehler : Color.slBlau).opacity(0.15), in: RoundedRectangle(cornerRadius: 9))
                if e.blockiert {
                    Image(systemName: "xmark.shield.fill").font(.caption2).foregroundStyle(Color.slFehler)
                        .background(Circle().fill(Color.slKarte)).offset(x: 4, y: 4)
                }
            }
            VStack(alignment: .leading, spacing: 1) {
                Text(e.domain).font(.footnote.weight(.medium)).lineLimit(1).truncationMode(.head)
                    .foregroundStyle(e.blockiert ? Color.slFehler : Color.slText)
                    .strikethrough(e.blockiert, color: Color.slFehler.opacity(0.5))
                Text(e.geraet).font(.caption).foregroundStyle(Color.slText2).lineLimit(1)
            }
            Spacer(minLength: 4)
            Text(F.uhr(e.ts)).font(.caption2.monospacedDigit()).foregroundStyle(Color.slText3)
        }
    }

    private func basis(_ d: String) -> String {
        let t = d.split(separator: ".")
        return t.count >= 2 ? String(t[t.count - 2]) : d
    }

    private func schleife() async {
        while !Task.isCancelled {
            if !pausiert { await abholen() }
            try? await Task.sleep(for: .seconds(2))
        }
    }

    private func abholen() async {
        let seit = eintraege.first?.ts ?? ""
        let pfad = "/api/app/live" + (seit.isEmpty ? "" : "?seit=" + (seit.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""))
        do {
            let a = try await dienst.holen(pfad, LiveAntwort.self, timeout: 10)
            fehler = (a.fehler?.isEmpty ?? true) ? nil : a.fehler
            if !a.eintraege.isEmpty {
                let bekannt = Set(eintraege.prefix(300).map(\.id))
                let neu = a.eintraege.filter { !bekannt.contains($0.id) }
                withAnimation(.easeOut(duration: 0.25)) {
                    eintraege.insert(contentsOf: neu, at: 0)
                    if eintraege.count > 1000 { eintraege.removeLast(eintraege.count - 1000) }
                }
            }
            if let r = a.live {
                raten.append(RatenPunkt(zeit: .now, down: r.down ?? 0, up: r.up ?? 0))
                if raten.count > 90 { raten.removeFirst(raten.count - 90) }
            }
        } catch {
            fehler = error.localizedDescription
        }
    }

    private func regel(_ domain: String, _ aktion: String) {
        Task {
            if let f = await dienst.regel(domain, aktion) {
                zeigen(f)
            } else {
                zeigen(aktion == "blockieren" ? "\(domain) wird blockiert" : aktion == "freigeben" ? "\(domain) ist freigegeben" : "Regel für \(domain) entfernt")
            }
        }
    }

    private func zeigen(_ text: String) {
        withAnimation { meldung = text }
        Task {
            try? await Task.sleep(for: .seconds(2.5))
            withAnimation { if meldung == text { meldung = nil } }
        }
    }
}

struct AnfrageDetail: View {
    var anfrage: Anfrage
    var aktion: (String) -> Void
    @Environment(\.dismiss) private var schliessen

    var body: some View {
        NavigationStack {
            List {
                Section {
                    feld("Domain", anfrage.domain)
                    feld("Gerät", anfrage.geraet)
                    feld("IP", anfrage.ip)
                    feld("Zeit", F.uhr(anfrage.ts))
                    feld("Typ", anfrage.typ ?? "")
                    feld("Ergebnis", anfrage.blockiert ? "blockiert" : (anfrage.cache == true ? "aus dem Zwischenspeicher" : "erlaubt"))
                    if let r = anfrage.regel, !r.isEmpty { feld("Regel", r) }
                    if let ms = anfrage.ms { feld("Antwortzeit", F.zahl(ms, 1) + " ms") }
                }
                .listRowBackground(Color.slKarte)
                Section {
                    if anfrage.blockiert {
                        Button { aktion("freigeben"); schliessen() } label: { Label("Immer erlauben", systemImage: "checkmark.shield") }
                    } else {
                        Button(role: .destructive) { aktion("blockieren"); schliessen() } label: { Label("Immer blockieren", systemImage: "hand.raised") }
                    }
                    Button { aktion("entfernen"); schliessen() } label: { Label("Eigene Regel entfernen", systemImage: "arrow.uturn.backward") }
                } footer: {
                    Text("Wirkt für alle Geräte im Heimnetz. Eigene Regeln findest du in den Einstellungen.")
                }
                .listRowBackground(Color.slKarte)
            }
            .scrollContentBackground(.hidden)
            .background(Color.slHintergrund)
            .navigationTitle("Anfrage")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Fertig") { schliessen() } } }
        }
        .presentationDetents([.medium, .large])
    }

    private func feld(_ l: String, _ r: String) -> some View {
        HStack(alignment: .top) {
            Text(l).foregroundStyle(Color.slText2)
            Spacer()
            Text(r).multilineTextAlignment(.trailing).textSelection(.enabled)
        }
        .font(.footnote)
    }
}
