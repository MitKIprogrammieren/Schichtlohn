import SwiftUI

// Farben wie in SchichtLohn (dunkler Stil)
extension Color {
    static let slHintergrund = Color(hex: "050706")
    static let slKarte = Color(hex: "0b100d")
    static let slRand = Color(hex: "1f2a23")
    static let slSpur = Color(hex: "1c2620")
    static let slText = Color(hex: "eef4f0")
    static let slText2 = Color(hex: "a9b7ae")
    static let slText3 = Color(hex: "6f7d74")
    static let slAkzent = Color(hex: "3fd47f")
    static let slBlau = Color(hex: "4aa3ff")
    static let slWarnung = Color(hex: "f2b84b")
    static let slFehler = Color(hex: "ff6b5e")

    init(hex: String) {
        var s = hex
        if s.hasPrefix("#") { s.removeFirst() }
        let wert = UInt64(s.prefix(6), radix: 16) ?? 0x999999
        self.init(red: Double((wert >> 16) & 0xff) / 255,
                  green: Double((wert >> 8) & 0xff) / 255,
                  blue: Double(wert & 0xff) / 255)
    }
}

struct Karte<Inhalt: View>: View {
    var titel: String? = nil
    var symbol: String? = nil
    @ViewBuilder var inhalt: () -> Inhalt

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let titel {
                HStack(spacing: 6) {
                    if let symbol { Image(systemName: symbol).foregroundStyle(Color.slAkzent) }
                    Text(titel).font(.subheadline.weight(.semibold)).foregroundStyle(Color.slText)
                }
            }
            inhalt()
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.slKarte, in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color.slRand, lineWidth: 0.5))
    }
}

struct Kachel: View {
    var titel: String
    var wert: String
    var einheit: String = ""
    var farbe: Color = .slText

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(titel).font(.caption).foregroundStyle(Color.slText2)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(wert).font(.title3.weight(.semibold)).monospacedDigit().foregroundStyle(farbe)
                if !einheit.isEmpty { Text(einheit).font(.caption).foregroundStyle(Color.slText3) }
            }
            .lineLimit(1).minimumScaleFactor(0.6)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.slSpur, in: RoundedRectangle(cornerRadius: 10))
    }
}

struct Plakette: View {
    var text: String
    var farbe: Color

    var body: some View {
        HStack(spacing: 5) {
            Circle().fill(farbe).frame(width: 7, height: 7)
            Text(text).font(.caption.weight(.semibold))
        }
        .foregroundStyle(farbe)
        .padding(.horizontal, 9).padding(.vertical, 4)
        .background(farbe.opacity(0.14), in: Capsule())
    }
}

struct Punkt: View {
    var an: Bool?
    var body: some View {
        Circle().fill(an == true ? Color.slAkzent : an == false ? Color.slFehler : Color.slText3)
            .frame(width: 8, height: 8)
    }
}

enum F {
    static let de = Locale(identifier: "de_DE")

    static func zahl(_ x: Double, _ stellen: Int = 0) -> String {
        x.formatted(.number.precision(.fractionLength(stellen)).locale(de))
    }

    /// Bit pro Sekunde → "12,4" (Mbit/s)
    static func mbit(_ bps: Double?) -> String {
        let m = (bps ?? 0) / 1_000_000
        return zahl(m, m >= 100 ? 0 : 1)
    }

    static func bytes(_ b: Double?) -> String {
        let b = b ?? 0
        if b >= 1e9 { return zahl(b / 1e9, 1) + " GB" }
        if b >= 1e6 { return zahl(b / 1e6, 0) + " MB" }
        return zahl(b / 1e3, 0) + " kB"
    }

    static func dauer(_ sek: Int) -> String {
        let t = sek / 86400, h = (sek % 86400) / 3600, m = (sek % 3600) / 60
        if t > 0 { return "\(t) T \(h) h" }
        if h > 0 { return "\(h) h \(m) min" }
        return "\(m) min"
    }

    static func zeit(_ ts: Double) -> String {
        let d = Date(timeIntervalSince1970: ts)
        let f = DateFormatter()
        f.locale = de
        f.dateFormat = Calendar.current.isDateInToday(d) ? "'heute' HH:mm" : Calendar.current.isDateInYesterday(d) ? "'gestern' HH:mm" : "dd.MM. HH:mm"
        return f.string(from: d)
    }

    private static let isoA: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()
    private static let isoB = ISO8601DateFormatter()

    /// AdGuard-Zeit ("2026-12-05T19:10:03.123456789+01:00") → "19:10:03"
    static func uhr(_ iso: String) -> String {
        var s = iso
        // Nanosekunden auf Millisekunden kürzen, sonst versteht der Formatter es nicht
        if let punkt = s.firstIndex(of: "."), let ende = s[punkt...].firstIndex(where: { $0 == "+" || $0 == "-" || $0 == "Z" }) {
            let bruch = s[s.index(after: punkt)..<ende].prefix(3)
            s = String(s[..<punkt]) + "." + bruch + String(s[ende...])
        }
        guard let d = isoA.date(from: s) ?? isoB.date(from: s) else { return "" }
        return d.formatted(.dateTime.hour().minute().second().locale(de))
    }
}
