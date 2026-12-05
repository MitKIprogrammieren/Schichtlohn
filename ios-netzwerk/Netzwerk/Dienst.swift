import Foundation
import Observation

struct DienstFehler: LocalizedError {
    var text: String
    var errorDescription: String? { text }
}

/// Spricht mit Pulswerk (LXC „werke“). Im Heimnetz über die lokale Adresse,
/// unterwegs automatisch über Tailscale.
@MainActor
@Observable
final class Dienst {
    var lokal: String { didSet { UserDefaults.standard.set(lokal, forKey: "lokal"); basis = nil } }
    var fern: String { didSet { UserDefaults.standard.set(fern, forKey: "fern"); basis = nil } }

    private(set) var basis: URL?
    var verbunden: String = "–"

    var uebersicht: Uebersicht?
    var fehler: String?
    var laedt = false

    init() {
        lokal = UserDefaults.standard.string(forKey: "lokal") ?? "http://192.168.1.43:8088"
        fern = UserDefaults.standard.string(forKey: "fern") ?? "http://100.73.46.70:8088"
    }

    private let dekoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    private func url(_ s: String) -> URL? {
        var a = s.trimmingCharacters(in: .whitespacesAndNewlines)
        while a.hasSuffix("/") { a.removeLast() }
        if a.isEmpty { return nil }
        if !a.lowercased().hasPrefix("http") { a = "http://" + a }
        return URL(string: a)
    }

    /// Erst das Heimnetz probieren, dann Tailscale
    private func basisFinden() async throws -> URL {
        if let b = basis { return b }
        for (name, adr) in [("Heimnetz", lokal), ("Tailscale", fern)] {
            guard let u = url(adr) else { continue }
            var r = URLRequest(url: u.appendingPathComponent("api/app/speedtest"), timeoutInterval: name == "Heimnetz" ? 2 : 6)
            r.cachePolicy = .reloadIgnoringLocalCacheData
            if let antwort = try? await URLSession.shared.data(for: r), (antwort.1 as? HTTPURLResponse)?.statusCode == 200 {
                basis = u
                verbunden = name
                return u
            }
        }
        verbunden = "keine Verbindung"
        throw DienstFehler(text: "Pulswerk ist weder im Heimnetz noch über Tailscale erreichbar.")
    }

    func holen<T: Decodable>(_ pfad: String, _ typ: T.Type, timeout: TimeInterval = 20) async throws -> T {
        let b = try await basisFinden()
        guard let u = URL(string: b.absoluteString + pfad) else { throw DienstFehler(text: "Ungültige Adresse") }
        var r = URLRequest(url: u, timeoutInterval: timeout)
        r.cachePolicy = .reloadIgnoringLocalCacheData
        do {
            let (d, a) = try await URLSession.shared.data(for: r)
            try pruefen(d, a)
            return try dekoder.decode(T.self, from: d)
        } catch let e as URLError {
            basis = nil   // beim nächsten Mal neu suchen (Heimnetz ↔ unterwegs)
            throw e
        }
    }

    @discardableResult
    func senden(_ pfad: String, _ daten: [String: Any]) async throws -> Data {
        let b = try await basisFinden()
        guard let u = URL(string: b.absoluteString + pfad) else { throw DienstFehler(text: "Ungültige Adresse") }
        var r = URLRequest(url: u, timeoutInterval: 20)
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try JSONSerialization.data(withJSONObject: daten)
        let (d, a) = try await URLSession.shared.data(for: r)
        try pruefen(d, a)
        return d
    }

    private func pruefen(_ d: Data, _ a: URLResponse) throws {
        let code = (a as? HTTPURLResponse)?.statusCode ?? 0
        if code >= 400 {
            let j = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any]
            throw DienstFehler(text: (j?["fehler"] as? String) ?? "Pulswerk meldet \(code)")
        }
    }

    func dekodieren<T: Decodable>(_ d: Data, _ typ: T.Type) -> T? { try? dekoder.decode(T.self, from: d) }

    // MARK: Übersicht

    func uebersichtLaden() async {
        laedt = true
        defer { laedt = false }
        do {
            uebersicht = try await holen("/api/app/uebersicht", Uebersicht.self)
            fehler = nil
        } catch {
            fehler = error.localizedDescription
        }
    }

    func schutz(an: Bool, minuten: Int = 0) async {
        do {
            let d = try await senden("/api/app/schutz", ["an": an, "minuten": minuten])
            if let neu = dekodieren(d, AdGuardStand.self), neu.ok { uebersicht?.adguard = neu }
            fehler = nil
        } catch {
            fehler = error.localizedDescription
        }
    }

    func regel(_ domain: String, _ aktion: String) async -> String? {
        do {
            try await senden("/api/app/regel", ["domain": domain, "aktion": aktion])
            return nil
        } catch {
            return error.localizedDescription
        }
    }
}
