import SwiftUI

struct SpeedtestView: View {
    @Environment(Dienst.self) private var dienst
    @State private var quelle = 0          // 0 = Leitung (NUC), 1 = dieses iPhone
    @State private var zustand: SpeedZustand?
    @State private var iphone = IPhoneMessung()
    @State private var fehler: String?

    private var laeuft: Bool { quelle == 0 ? (zustand?.laeuft ?? false) : iphone.laeuft }

    var body: some View {
        Seite(titel: "Speedtest") {
            Picker("Messen", selection: $quelle) {
                Text("Leitung").tag(0)
                Text("Dieses iPhone").tag(1)
            }
            .pickerStyle(.segmented)
            .disabled(laeuft)

            Text(quelle == 0
                 ? "Der NUC misst die Internetleitung direkt am Kabel – ohne WLAN dazwischen."
                 : "Misst WLAN und Internet zusammen, so wie das iPhone es gerade erlebt.")
                .font(.caption).foregroundStyle(Color.slText3).frame(maxWidth: .infinity, alignment: .leading)

            anzeige
            if let f = fehler ?? (quelle == 0 ? zustand?.fehler : iphone.fehler), !f.isEmpty {
                Text(f).font(.footnote).foregroundStyle(Color.slFehler)
            }

            Button {
                Task { await starten() }
            } label: {
                Text(laeuft ? "Läuft …" : "Test starten")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 12)
            }
            .buttonStyle(.borderedProminent)
            .disabled(laeuft)

            verlauf
        }
        .task {
            await zustandLaden()
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(zustand?.laeuft == true ? 0.7 : 10))
                await zustandLaden()
            }
        }
    }

    // MARK: Anzeige

    private var anzeige: some View {
        let phase = quelle == 0 ? (zustand?.phase ?? "") : iphone.phase
        let live = quelle == 0 ? (zustand?.wert ?? 0) : iphone.wert
        let erg: SpeedErgebnis? = quelle == 0 ? zustand?.ergebnis ?? zustand?.verlauf?.first(where: { $0.quelle != "iPhone" }) : iphone.ergebnis
        let gross: Double = laeuft && (phase == "down" || phase == "up") ? live : (erg?.down ?? 0)
        let titel = laeuft ? (phase == "ping" ? "Ping wird gemessen" : phase == "up" ? "Upload" : "Download") : "Download"
        return Karte {
            VStack(spacing: 4) {
                Text(F.mbit(gross))
                    .font(.system(size: 54, weight: .semibold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(laeuft && phase == "up" ? Color.slAkzent : Color.slBlau)
                    .contentTransition(.numericText())
                    .animation(.easeOut(duration: 0.3), value: gross)
                Text("Mbit/s · \(titel)").font(.footnote).foregroundStyle(Color.slText2)
                if laeuft { ProgressView().padding(.top, 4) }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 8)
            HStack(spacing: 8) {
                Kachel(titel: "Upload", wert: erg.map { F.mbit($0.up) } ?? "–", einheit: "Mbit/s", farbe: .slAkzent)
                Kachel(titel: "Ping", wert: erg.map { F.zahl($0.ping, 0) } ?? "–", einheit: "ms")
                Kachel(titel: "Jitter", wert: erg.map { F.zahl($0.jitter ?? 0, 0) } ?? "–", einheit: "ms")
            }
        }
    }

    private var verlauf: some View {
        let liste = (zustand?.verlauf ?? []).filter { quelle == 0 ? $0.quelle != "iPhone" : $0.quelle == "iPhone" }
        return Karte(titel: "Letzte Tests", symbol: "clock.arrow.circlepath") {
            if liste.isEmpty {
                Text("Noch keine Messung").font(.footnote).foregroundStyle(Color.slText3)
            }
            ForEach(liste.prefix(15)) { e in
                HStack {
                    Text(F.zeit(e.zeit)).foregroundStyle(Color.slText2)
                    Spacer()
                    Text("↓ \(F.mbit(e.down))").foregroundStyle(Color.slBlau)
                    Text("↑ \(F.mbit(e.up))").foregroundStyle(Color.slAkzent).frame(width: 64, alignment: .trailing)
                    Text("\(F.zahl(e.ping, 0)) ms").foregroundStyle(Color.slText3).frame(width: 50, alignment: .trailing)
                }
                .font(.footnote.monospacedDigit())
            }
        }
    }

    // MARK: Ablauf

    private func zustandLaden() async {
        if let z = try? await dienst.holen("/api/app/speedtest", SpeedZustand.self, timeout: 10) { zustand = z }
    }

    private func starten() async {
        fehler = nil
        if quelle == 0 {
            do {
                let d = try await dienst.senden("/api/app/speedtest", [:])
                if let z = dienst.dekodieren(d, SpeedZustand.self) { zustand = z }
            } catch {
                fehler = error.localizedDescription
            }
        } else {
            await iphone.messen()
            if let e = iphone.ergebnis {
                try? await dienst.senden("/api/app/speedtest/iphone", ["down": e.down, "up": e.up, "ping": e.ping, "jitter": e.jitter ?? 0])
                await zustandLaden()
            }
        }
    }
}

// MARK: - Messung direkt vom iPhone gegen speed.cloudflare.com

@MainActor
@Observable
final class IPhoneMessung {
    var laeuft = false
    var phase = ""
    var wert = 0.0
    var fehler: String?
    var ergebnis: SpeedErgebnis?

    func messen() async {
        laeuft = true
        fehler = nil
        wert = 0
        defer { laeuft = false; phase = "" }
        do {
            phase = "ping"
            let (ping, jitter) = try await pingMessen()
            phase = "down"
            let down = await durchsatz(runter: true)
            phase = "up"
            let up = await durchsatz(runter: false)
            ergebnis = SpeedErgebnis(zeit: Date().timeIntervalSince1970, down: down, up: up, ping: ping, jitter: jitter, quelle: "iPhone")
        } catch {
            fehler = error.localizedDescription
        }
    }

    private func pingMessen() async throws -> (Double, Double) {
        var werte: [Double] = []
        let url = URL(string: "https://speed.cloudflare.com/__down?bytes=0")!
        for _ in 0..<8 {
            var r = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 5)
            r.httpMethod = "GET"
            let t = Date()
            if (try? await URLSession.shared.data(for: r)) != nil { werte.append(Date().timeIntervalSince(t) * 1000) }
        }
        guard let min = werte.min(), let max = werte.max() else {
            throw DienstFehler(text: "speed.cloudflare.com ist nicht erreichbar.")
        }
        return (min, max - min)
    }

    private func durchsatz(runter: Bool, dauer: Double = 9) async -> Double {
        let zaehler = Zaehler()
        let session = URLSession(configuration: .ephemeral, delegate: zaehler, delegateQueue: nil)
        let nutzlast = Data(count: 25_000_000)
        func neueAufgabe() -> URLSessionTask {
            if runter {
                return session.dataTask(with: URL(string: "https://speed.cloudflare.com/__down?bytes=200000000")!)
            }
            var r = URLRequest(url: URL(string: "https://speed.cloudflare.com/__up")!)
            r.httpMethod = "POST"
            r.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            return session.uploadTask(with: r, from: nutzlast)
        }
        zaehler.neu = { neueAufgabe().resume() }
        for _ in 0..<4 { neueAufgabe().resume() }

        let start = Date()
        var warmBytes: Int64 = 0
        var warmZeit: Date?
        while Date().timeIntervalSince(start) < dauer {
            try? await Task.sleep(for: .milliseconds(400))
            let jetzt = Date()
            if warmZeit == nil, jetzt.timeIntervalSince(start) >= 1.5 {
                warmZeit = jetzt
                warmBytes = zaehler.bytes
            } else if let w = warmZeit {
                wert = Double(zaehler.bytes - warmBytes) * 8 / jetzt.timeIntervalSince(w)
            }
        }
        zaehler.neu = nil
        session.invalidateAndCancel()
        guard let w = warmZeit else { return 0 }
        return Double(zaehler.bytes - warmBytes) * 8 / Date().timeIntervalSince(w)
    }
}

/// Zählt empfangene bzw. gesendete Bytes aller laufenden Aufgaben
final class Zaehler: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let sperre = NSLock()
    private var _bytes: Int64 = 0
    var neu: (() -> Void)?

    var bytes: Int64 { sperre.lock(); defer { sperre.unlock() }; return _bytes }

    private func dazu(_ n: Int64) { sperre.lock(); _bytes += n; sperre.unlock() }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        dazu(Int64(data.count))
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                    totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        dazu(bytesSent)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        // Fertige Aufgabe sofort ersetzen, damit die Leitung voll bleibt
        if let n = neu { DispatchQueue.main.async { n() } }
    }
}
