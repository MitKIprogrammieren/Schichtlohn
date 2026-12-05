import SwiftUI

struct EinstellungenView: View {
    @Environment(Dienst.self) private var dienst
    @Environment(\.dismiss) private var schliessen
    @State private var regeln: [Regel] = []
    @State private var regelnFehler: String?
    @State private var neueDomain = ""

    var body: some View {
        @Bindable var d = dienst
        NavigationStack {
            Form {
                Section {
                    TextField("Heimnetz", text: $d.lokal).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Unterwegs (Tailscale)", text: $d.fern).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    HStack {
                        Text("Verbunden über")
                        Spacer()
                        Text(dienst.verbunden).foregroundStyle(Color.slText2)
                    }
                } header: {
                    Text("Pulswerk")
                } footer: {
                    Text("Die App probiert zuerst das Heimnetz und nimmt sonst Tailscale. Unterwegs muss Tailscale auf dem iPhone an sein.")
                }

                Section {
                    HStack {
                        TextField("domain.de", text: $neueDomain).textInputAutocapitalization(.never).autocorrectionDisabled()
                        Button("Blockieren") { Task { await aendern(neueDomain, "blockieren"); neueDomain = "" } }
                            .disabled(neueDomain.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                    if let f = regelnFehler { Text(f).font(.footnote).foregroundStyle(Color.slFehler) }
                    ForEach(regeln) { r in
                        HStack {
                            Image(systemName: r.art == "frei" ? "checkmark.shield" : "hand.raised")
                                .foregroundStyle(r.art == "frei" ? Color.slAkzent : Color.slFehler)
                            Text(r.domain).font(.footnote)
                            Spacer()
                            Text(r.art == "frei" ? "erlaubt" : "blockiert").font(.caption).foregroundStyle(Color.slText3)
                        }
                        .swipeActions {
                            Button(role: .destructive) { Task { await aendern(r.domain, "entfernen") } } label: { Label("Entfernen", systemImage: "trash") }
                        }
                    }
                } header: {
                    Text("Eigene AdGuard-Regeln")
                } footer: {
                    Text("Zum Entfernen nach links wischen.")
                }

                Section("Im Browser öffnen") {
                    Link("Netzwerk-Werk (Verkehr pro Gerät)", destination: URL(string: "http://192.168.1.43:8098")!)
                    Link("AdGuard Home", destination: URL(string: "http://192.168.1.34")!)
                    Link("FritzBox", destination: URL(string: "http://192.168.1.1")!)
                    Link("Pulswerk", destination: URL(string: "http://192.168.1.43:8088")!)
                }
            }
            .scrollContentBackground(.hidden)
            .background(Color.slHintergrund)
            .navigationTitle("Einstellungen")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Fertig") { schliessen() } } }
            .task { await laden() }
        }
    }

    private func laden() async {
        do {
            regeln = try await dienst.holen("/api/app/regeln", RegelnAntwort.self).regeln
            regelnFehler = nil
        } catch {
            regelnFehler = error.localizedDescription
        }
    }

    private func aendern(_ domain: String, _ aktion: String) async {
        if let f = await dienst.regel(domain, aktion) { regelnFehler = f }
        await laden()
    }
}
