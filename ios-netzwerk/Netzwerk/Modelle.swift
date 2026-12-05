import Foundation

struct NameAnzahl: Decodable, Identifiable, Hashable {
    var name: String
    var anzahl: Int
    var id: String { name }
}

struct AdGuardStand: Decodable {
    var ok: Bool
    var fehler: String?
    var schutz: Bool?
    var pauseSek: Int?
    var anfragen: Int?
    var blockiert: Int?
    var prozent: Double?
    var antwortMs: Double?
    var topBlockiert: [NameAnzahl]?
    var topDomains: [NameAnzahl]?
    var topClients: [NameAnzahl]?
    var version: String?
}

struct Leitung: Decodable {
    var ok: Bool
    var fehler: String?
    var art: String?
    var leitung: String?
    var maxDown: Double?
    var maxUp: Double?
    var down: Double?
    var up: Double?
    var verbunden: Bool?
    var onlineSek: Int?
    var ip: String?
}

struct Rate: Decodable {
    var down: Double?
    var up: Double?
}

struct Warnung: Decodable, Identifiable {
    var ts: Int
    var art: String
    var ip: String?
    var text: String?
    var name: String?
    var id: String { "\(ts)-\(ip ?? "")-\(art)" }
}

struct NetzKurz: Decodable {
    var online: Int?
    var heute: Double?
    var monat: Double?
    var live: Rate?
    var warnungen: [Warnung]?
}

struct Wlan: Decodable, Identifiable {
    var nr: Int
    var ssid: String
    var an: Bool
    var kanal: String?
    var standard: String?
    var band: String?
    var id: Int { nr }
}

struct FritzKurz: Decodable {
    var aktiv: Int?
    var wlan: [Wlan]?
}

struct DienstEintrag: Decodable, Identifiable {
    var name: String
    var rolle: String?
    var ip: String
    var online: Bool?
    var aus: Bool?
    var art: String?
    var id: String { ip + name }
}

struct SpeedErgebnis: Decodable, Identifiable {
    var zeit: Double
    var down: Double
    var up: Double
    var ping: Double
    var jitter: Double?
    var quelle: String?
    var id: String { "\(zeit)-\(quelle ?? "")" }
}

struct Uebersicht: Decodable {
    var zeit: Double
    var adguard: AdGuardStand
    var wan: Leitung
    var netz: NetzKurz
    var fritz: FritzKurz
    var dienste: [DienstEintrag]
    var speedtest: SpeedErgebnis?
}

struct Anfrage: Decodable, Identifiable, Hashable {
    var ts: String
    var domain: String
    var typ: String?
    var ip: String
    var geraet: String
    var blockiert: Bool
    var grund: String?
    var regel: String?
    var ms: Double?
    var cache: Bool?
    var id: String { ts + "|" + domain + "|" + ip + "|" + (typ ?? "") }
}

struct LiveAntwort: Decodable {
    var zeit: Double
    var eintraege: [Anfrage]
    var live: Rate?
    var fehler: String?
}

struct FritzGeraet: Decodable, Identifiable {
    var ip: String
    var mac: String
    var name: String
    var fritzname: String?
    var aktiv: Bool
    var art: String
    var port: String?
    var tempo: Double?
    var gast: Bool?
    var modell: String?
    var heute: Double?
    var id: String { mac.isEmpty ? ip + name : mac }
}

struct GeraeteAntwort: Decodable {
    var ok: Bool
    var fehler: String?
    var geraete: [FritzGeraet]
    var wlan: [Wlan]?
}

struct SpeedZustand: Decodable {
    var laeuft: Bool
    var phase: String
    var wert: Double
    var fehler: String?
    var ergebnis: SpeedErgebnis?
    var verlauf: [SpeedErgebnis]?
}

struct Regel: Decodable, Identifiable {
    var domain: String
    var art: String
    var id: String { art + domain }
}

struct RegelnAntwort: Decodable {
    var regeln: [Regel]
}

struct VerlaufPunkt: Decodable, Identifiable {
    var ts: Double
    var down: Double
    var up: Double
    var id: Double { ts }
}

struct Verbrauch: Decodable, Identifiable {
    var ip: String
    var name: String?
    var rx: Double
    var tx: Double
    var id: String { ip }
}

struct VerlaufAntwort: Decodable {
    var verlauf: [VerlaufPunkt]
    var tag: [Verbrauch]
}
