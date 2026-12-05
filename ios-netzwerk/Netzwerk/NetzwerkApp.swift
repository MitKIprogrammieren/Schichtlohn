import SwiftUI

@main
struct NetzwerkApp: App {
    @State private var dienst = Dienst()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            TabView {
                UebersichtView()
                    .tabItem { Label("Übersicht", systemImage: "square.grid.2x2") }
                LiveView()
                    .tabItem { Label("Live", systemImage: "waveform.path.ecg") }
                GeraeteView()
                    .tabItem { Label("Geräte", systemImage: "laptopcomputer.and.iphone") }
                SpeedtestView()
                    .tabItem { Label("Speedtest", systemImage: "speedometer") }
            }
            .environment(dienst)
            .preferredColorScheme(.dark)
            .tint(.slAkzent)
        }
        .onChange(of: phase) { _, neu in
            if neu == .active { Task { await dienst.uebersichtLaden() } }
        }
    }
}

/// Gemeinsamer Hintergrund für alle Reiter
struct Seite<Inhalt: View>: View {
    var titel: String
    @ViewBuilder var inhalt: () -> Inhalt

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 12) { inhalt() }
                    .padding(.horizontal, 14)
                    .padding(.bottom, 24)
            }
            .background(Color.slHintergrund)
            .navigationTitle(titel)
            .toolbarBackground(Color.slHintergrund, for: .navigationBar)
        }
    }
}
