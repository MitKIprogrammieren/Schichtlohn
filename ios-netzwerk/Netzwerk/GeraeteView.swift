import SwiftUI

struct GeraeteView: View {
    @Environment(Dienst.self) private var dienst
    @State private var antwort: GeraeteAntwort?
    @State private var fehler: String?
    @State private var suche = ""
    @State private var nurAktiv = true

    private var liste: [FritzGeraet] {
        (antwort?.geraete ?? []).filter { g in
            (!nurAktiv || g.aktiv) &&
            (suche.isEmpty || g.name.localizedCaseInsensitiveContains(suche) || g.ip.contains(suche) || g.mac.localizedCaseInsensitiveContains(suche))
        }
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Picker("Anzeige", selection: $nurAktiv) {
                        Text("Aktiv \(antwort?.geraete.filter(\.aktiv).count ?? 0)").tag(true)
                        Text("Alle \(antwort?.geraete.count ?? 0)").tag(false)
                    }
                    .pickerStyle(.segmented)
                    .listRowBackground(Color.clear)
                    if let f = fehler ?? ((antwort?.ok == false) ? antwort?.fehler : nil) {
                        Label(f, systemImage: "exclamationmark.triangle").font(.footnote).foregroundStyle(Color.slFehler)
                            .listRowBackground(Color.slKarte)
                    }
                    ForEach(liste) { g in
                        NavigationLink { GeraetDetail(geraet: g) } label: { zeile(g) }
                            .listRowBackground(Color.slKarte)
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(Color.slHintergrund)
            .navigationTitle("Geräte")
            .searchable(text: $suche, prompt: "Name, IP oder MAC")
            .refreshable { await laden() }
            .overlay { if antwort == nil && fehler == nil { ProgressView() } }
        }
        .task {
            await laden()
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(30))
                await laden()
            }
        }
    }

    private func laden() async {
        do {
            antwort = try await dienst.holen("/api/app/geraete", GeraeteAntwort.self, timeout: 30)
            fehler = nil
        } catch {
            fehler = error.localizedDescription
        }
    }

    private func zeile(_ g: FritzGeraet) -> some View {
        HStack(spacing: 10) {
            Image(systemName: symbol(g))
                .frame(width: 30, height: 30)
                .foregroundStyle(g.aktiv ? Color.slAkzent : Color.slText3)
                .background((g.aktiv ? Color.slAkzent : Color.slText3).opacity(0.13), in: RoundedRectangle(cornerRadius: 8))
            VStack(alignment: .leading, spacing: 1) {
                HStack(spacing: 4) {
                    Text(g.name).font(.footnote.weight(.medium)).lineLimit(1)
                    if g.gast == true { Text("Gast").font(.caption2).foregroundStyle(Color.slWarnung) }
                }
                Text(g.ip.isEmpty ? g.mac : g.ip).font(.caption.monospaced()).foregroundStyle(Color.slText2)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 1) {
                if let h = g.heute, h > 0 { Text(F.bytes(h)).font(.caption.monospacedDigit()) }
                Text(verbindung(g)).font(.caption2).foregroundStyle(Color.slText3)
            }
        }
    }
}

func symbol(_ g: FritzGeraet) -> String {
    let n = g.name.lowercased()
    if n.contains("iphone") { return "iphone" }
    if n.contains("ipad") { return "ipad" }
    if n.contains("mac") || n.contains("imac") { return "desktopcomputer" }
    if n.contains("tv") || n.contains("fernseher") { return "tv" }
    if n.contains("drucker") || n.contains("x1c") || n.contains("h2") || n.contains("a1") || n.contains("bambu") { return "printer" }
    if n.contains("nas") || n.contains("ds") || n.contains("proxmox") || n.contains("nuc") || n.contains("server") { return "server.rack" }
    return g.art == "wlan" ? "wifi" : "cable.connector"
}

func verbindung(_ g: FritzGeraet) -> String {
    let art = g.art == "wlan" ? "WLAN" : g.art == "lan" ? "LAN" : "–"
    if let t = g.tempo, t > 0 { return "\(art) · \(Int(t)) Mbit/s" }
    return art
}

struct GeraetDetail: View {
    var geraet: FritzGeraet

    var body: some View {
        List {
            Section {
                feld("Status", geraet.aktiv ? "online" : "offline")
                feld("IP", geraet.ip)
                feld("MAC", geraet.mac)
                feld("Verbindung", verbindung(geraet))
                if let p = geraet.port, !p.isEmpty, p != "0" { feld("FritzBox-Port", p) }
                if let n = geraet.fritzname, !n.isEmpty, n != geraet.name { feld("Name in der FritzBox", n) }
                if let m = geraet.modell, !m.isEmpty { feld("Modell", m) }
                if let h = geraet.heute, h > 0 { feld("Daten heute", F.bytes(h)) }
            }
            .listRowBackground(Color.slKarte)
        }
        .scrollContentBackground(.hidden)
        .background(Color.slHintergrund)
        .navigationTitle(geraet.name)
        .navigationBarTitleDisplayMode(.inline)
    }

    private func feld(_ l: String, _ r: String) -> some View {
        HStack {
            Text(l).foregroundStyle(Color.slText2)
            Spacer()
            Text(r).textSelection(.enabled)
        }
        .font(.footnote)
    }
}
