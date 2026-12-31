# Änderungen

## 0.9.0 – 31.12.2026

- Neue Zählung: SchichtLohn zählt jetzt ab 0.9. Die Null vorn heißt „noch nicht fertig“, die 1.0 kommt, wenn alles passt. 0.9.0 ist also neuer als 3.64.0.
- Aufgeräumt: Jede Sache gibt es nur noch an einer Stelle. Im Lager stehen fünf Knöpfe statt sieben: Einkaufsliste, Zu klären, Notizen, Bestandsliste und Suchen.
- Eine Einkaufsliste statt zwei: Der Warenkorb steckt jetzt mit drin. Shop antippen, dann geht alles auf einmal in den Warenkorb. Von der Liste nehmen und vormerken gilt auf allen Geräten.
- Neu „Zu klären“: nicht zugeordneter Verbrauch, unbekannte Fächer, Rollen zum Prüfen und der Abgleich mit den Rechnungen in einem Fenster. Gezählt wird nur, was jetzt dran ist. „Beim Verwenden prüfen“ meldet sich erst, wenn die Rolle in einem Drucker steckt.
- Neu: Ein Tipp auf eine Sorte zeigt zuerst eine Karte mit Bestand, Rollen und den häufigen Handgriffen (eine Rolle mehr oder weniger, nachkaufen, Notiz, Etikett). Das lange Formular öffnet sich über „Bearbeiten“.
- „Heute“: Oben steht, was dich braucht, und jede Zeile lässt sich antippen. Neu ist der Hinweis, wenn eine Rolle im Drucker fast leer ist – mit der Zahl der Ersatzrollen.
- Statistik: Verbrauch und Kosten nach Material, Farbe, Sorte, Drucker oder Zeit, dazu wie lange deine Sorten noch reichen. Die Fenster „Verbrauch“ und „Gesamt“ sind darin aufgegangen, Rückbuchungen zählen jetzt überall mit.
- Fehler behoben: Im Warenkorb, bei „Nachkaufen“, „Shop-Artikel zuordnen“ und „Über die Waage beschreiben“ (NFC) reagierten die Knöpfe nicht.
- Fehler behoben: Die Statistik sprang beim Nachladen auf die Drucker-Seite. Bei den kleinen Rollen im Lager steht jetzt auch das Fach (z. B. „H2C B1“), nicht nur der Drucker.
- Lager öffnet und klappt deutlich schneller auf, kleine graue Schrift ist in allen Stilen besser lesbar.

## 3.64.0 – 31.12.2026

- Neuer Stil „Hafen“ (Einstellungen → Design): neutral dunkel oder hell, Grün nur als Akzent, Leiste links, Suche oben und Statuszeile unten.
- Im Stil „Hafen“ ist das Lager am Computer eine Tabelle mit den Spalten Sorte, Preis, Spulen, Einzelne Rollen und Bestand. Der bisherige Stil bleibt eingestellt, bis du umschaltest.

## 3.63.10 – 21.12.2026

- Drucker mit nur einem Druckkopf (z. B. Prusa am Repetier-Server) zeigen jetzt einfach „Druckkopf“ statt „Kopf 1“.

## 3.63.9 – 21.12.2026

- Prusa am Repetier-Server: Beim Druckkopf steht jetzt „Kopf 1“ statt „AMS 1“, die richtige Rolle aus dem Lager (z. B. Jayo PETG statt einer ähnlichen Bambu-Sorte) und wie viel Gramm noch drauf sind.

## 3.63.8 – 21.12.2026

- Prusa am Repetier-Server hat jetzt ein Druckerbild: ein gezeichneter BEAR. Die Farbe der Druckteile lässt sich je Drucker einstellen (Einstellungen → Drucker), z. B. Orange und Weiß.

## 3.63.7 – 21.12.2026

- Prusa am Repetier-Server: Die Webcam läuft jetzt auch in SchichtLohn (Kamera-Taste beim Drucker). Hat ein Drucker im Repetier-Server keine Webcam, sagt SchichtLohn das, statt ein leeres Bild zu zeigen.

## 3.63.6 – 21.12.2026

- Prusa am Repetier-Server: Statt „AMS“ steht jetzt „Druckkopf“ (beim Snapmaker „Druckköpfe“); ist noch keine Rolle eingetragen, steht das dort. Die Kamera-Taste ist beim Prusa ausgeblendet, bis das Repetier-Kamerabild angebunden ist.

## 3.63.5 – 21.12.2026

- Repetier: Es reicht jetzt die IP-Adresse – SchichtLohn nimmt automatisch den Repetier-Port 3344 (auf der iPhone-Zahlentastatur gibt es keinen Doppelpunkt).

## 3.63.4 – 21.12.2026

- Zurückgenommen: Die Jayo-Pappspule (125 g) gilt nicht mehr automatisch für alle Jayo-Sorten. Beim Wiegen stehen jetzt „Jayo Pappspule“ (125 g) und „Jayo Plastikspule“ (127 g) zur Auswahl – ältere Jayo-Rollen sind auf Pappe, neuere auf Plastik.

## 3.63.3 – 21.12.2026

- Jayo-Pappspulen sind jetzt mit 125 g Leergewicht hinterlegt: Alle Jayo-Sorten rechnen an der Waage und im Lager automatisch mit diesem Gewicht, und „Jayo Pappspule“ steht in der Auswahl beim Wiegen. Selbst gewogene Werte bleiben erhalten.
- Das Leergewicht einer Sorte lässt sich jetzt auch über Claude ändern.

## 3.63.2 – 20.12.2026

- Neu: SL-Look für das Repetier-Touch-Display am Prusa – SchichtLohn-Farben und eine Kachel mit der Rolle aus dem Lager, dem letzten Druck und „Rolle tauschen“ direkt am Display. Installation per Befehl auf dem Pi (siehe repetier-touch/install.sh).
- Mehrere Drucker am selben Repetier-Server: jeden einzeln mit seinem Profil eintragen; die Kachel zeigt den Drucker, der am Display gerade gewählt ist.

## 3.63.1 – 20.12.2026

- Repetier: Die Angaben zum laufenden Druck kommen jetzt direkt vom Auftrag – Gramm stimmen auch, wenn der Druck aus der Warteschlange läuft. Fehlt Repetier das Volumen, rechnet SchichtLohn es aus der Filamentlänge (1,75 mm).

## 3.63.0 – 20.12.2026

- Neu: Drucker am Repetier-Server (z. B. Prusa BEAR am Raspberry Pi) einbinden – Einstellungen → Drucker → „Prusa / Repetier“. SchichtLohn zeigt Status, Fortschritt, Restzeit und Temperaturen.
- Der Extruder erscheint als „Kopf 1“: Rolle aus dem Lager eintragen, dann bucht SchichtLohn nach jedem Druck ab – Menge aus der Druckdatei, Gramm über die Dichte des Materials. Auch Sorten ohne Bambu-ID werden so abgebucht.
- Mehrere Repetier-Profile für dieselbe Maschine: SchichtLohn folgt automatisch dem, das gerade verbunden ist oder druckt.

## 3.62.3 – 20.12.2026

- Kamera einmessen: Klappt jetzt auch, wenn mehrere Teile unten durch einen Rand verbunden sind.

## 3.62.2 – 20.12.2026

- Kamera einmessen: Hohe, schlanke Teile werden jetzt zuverlässig erkannt.

## 3.62.1 – 20.12.2026

- Kamera einmessen: Wird ein Druck deutlich höher, misst SL bei offener Kamera-Ansicht von selbst nach. So passt der Körper auch oben an hohen Teilen.

## 3.62.0 – 20.12.2026

- Kamera misst sich selbst ein: Bei „Kamera + Umriss“ auf „Automatisch einmessen“ tippen. SL sucht die gedruckten Teile im Kamerabild und speichert die Lage, das dauert rund eine Minute. Von Hand geht es weiterhin.

## 3.61.4 – 19.12.2026

- Kamera einmessen geht nur noch, während der Drucker druckt. In der Pause steht die Platte anders, danach saß der Körper im Kamerabild falsch.

## 3.61.3 – 19.12.2026

- Körper im Kamerabild: Die Bahn, die gerade gedruckt wird, leuchtet. So sieht man das Teil wachsen.

## 3.61.2 – 19.12.2026

- Kamera von H2, X1 und P2S läuft flüssiger: acht statt zwei Bilder pro Sekunde. Beim A1, A1 mini und P1 liefert der Drucker selbst nur etwa ein Bild pro Sekunde.
- Kamera + Umriss: Im Kamerabild wählbar zwischen „Umriss“ und „Körper“. Der Körper wächst Schicht für Schicht auf der echten Platte, in deiner Filamentfarbe.
- Einmessen geht jetzt auch direkt an den gedruckten Teilen, das ist genauer als an den Plattenecken. Beim H2 passt die Vorgabe schon fast.

## 3.61.1 – 19.12.2026

- Meldet der Drucker während des Drucks eine Warnung oder einen Fehler, bleiben Würfel-Knopf, 3D-Ansicht, Fortschritt und Restzeit sichtbar.

## 3.61.0 – 19.12.2026

- Live-3D, neu „Kamera + Umriss“: Über dem Kamerabild liegt grün, wo die Teile laut Druckdatei stehen müssen. Ist eins umgefallen, verrutscht oder fehlt, siehst du es sofort.
- Jeder Drucker wird dafür einmal eingemessen: vier Punkte auf die Ecken der Druckplatte ziehen, bis der Umriss auf den Teilen sitzt, dann speichern. Am besten am Anfang eines Drucks.
- Gibt es für X1C, P1, H2S, H2C und H2D. Beim A1 und A1 mini nicht, weil sich dort die Platte unter der Kamera bewegt.

## 3.60.0 – 18.12.2026

- Live-3D: Die Düse ist jetzt im SchichtLohn-Look gezeichnet, dunkel mit grünen Schichten.
- H2C und H2D zeigen beide Düsen. Die gerade arbeitende leuchtet grün, die andere ist grau und angehoben. Oben im Bild steht dazu „Düse links“ oder „Düse rechts“.

## 3.59.1 – 18.12.2026

- Live-3D: Die Linie, die gerade gedruckt wird, hat jetzt die echte Filamentfarbe statt Rot. Tippst du unter der Ansicht auf „gerade gedruckt“, kannst du sie wieder leuchten lassen oder eine eigene Farbe wählen. Die Wahl merkt sich das Gerät.

## 3.59.0 – 18.12.2026

- Live-3D zeigt jetzt die echte Farbe der Rolle, die im AMS-Fach steckt, statt der Farbe aus der Druckdatei. Ist die Rolle im Lager dem Fach zugeordnet, zählt die Farbe aus dem Lager.
- Passt die Farbe nicht, tippst du unter der 3D-Ansicht auf das Filament und wählst eine andere. „Echte Farbe“ stellt sie zurück. Die Wahl gilt für den laufenden Druck auf allen Geräten.

## 3.58.0 – 18.12.2026

- Live-3D: Läuft ein Druck, hat der Drucker im Reiter Drucker einen Würfel-Knopf. Er zeigt das Teil in 3D, wie es gerade entsteht – in deinen Filamentfarben, die aktuelle Bahn leuchtet, die Düse fährt mit. Drehen mit einem Finger, Zoomen und Schieben mit zwei, Doppeltipp stellt die Ansicht zurück.
- Umschaltbar zwischen Linien, Körper und „+ Vorschau“ (das fertige Teil durchscheinend). Die Kamera liegt klein in der Ecke und lässt sich mit der 3D-Ansicht tauschen, Vollbild gibt es auch.
- Der Drucker meldet nur die Schicht, nicht die genaue Stelle der Düse. Innerhalb einer Schicht ist sie deshalb geschätzt und wird bei jedem Schichtwechsel abgeglichen.
- Gilt für Bambu-Drucker, bei denen IP-Adresse und Zugangscode eingetragen sind. Die Druckdatei muss auf dem Drucker liegen (Bambu Studio: „Gesendete Dateien auf externem Speicher speichern“).
- Server: Bricht ein Browser die Verbindung ab, steht das nicht mehr als Absturz im Protokoll.

## 3.57.2 – 17.12.2026

- Zeitraffer: Der Schalter „Ohne Druckkopf / Original“ steht jetzt direkt unter dem Video und wechselt auch das Video im Player – so siehst du den Unterschied sofort. Speichern und Teilen nehmen die gewählte Fassung.
- Zeitraffer: Gleichmäßige Abstände zwischen Video, Knöpfen, Angaben und Schichtbildern.
- Zeitraffer: Die Schichtzahl stimmt jetzt auch bei älteren Aufnahmen (vorher z. B. „Schicht 527 / 40“).

## 3.57.1 – 17.12.2026

- Zeitraffer: „Fassung ohne Druckkopf erstellen“ läuft jetzt im Hintergrund. Vorher kam nach kurzer Zeit „Server antwortet nicht“, weil das Erstellen einige Minuten dauert. Die App meldet sich, sobald die Fassung fertig ist – auch wenn du zwischendurch woanders hinschaust.

## 3.57.0 – 17.12.2026

- Druckerfehler mit Erklärung: Meldet ein Drucker einen Fehler (HMS oder Fehlercode), steht er im Reiter Drucker direkt beim Drucker – mit Bambus Erklärung auf Deutsch, dem Code und dem Knopf „Anleitung bei Bambu öffnen“. Von Hand abgebrochene Drucke zählen nicht als Fehler.
- Fehlerprotokoll als Historie: nach Tagen gegliedert, Filter Alle / Drucker / Server. Druckerfehler landen automatisch darin. Server-Fehler wie „Errno 32“ oder „timed out“ bekommen eine kurze Erklärung, was sie bedeuten und was zu tun ist.

## 3.56.0 – 17.12.2026

- Zeitraffer ohne Druckkopf: Nach jedem Druck entsteht zusätzlich eine Fassung, in der der Druckkopf herausgerechnet ist. Beim Speichern und Teilen wählst du „Ohne Druckkopf“ oder „Original“. In der App und auf der NAS bleibt alles unverändert, die Schichtbilder werden nicht angefasst.
- Für ältere Zeitraffer lässt sich die Fassung ohne Druckkopf mit einem Knopf nachträglich erstellen (dauert einige Minuten).
- Fehlerprotokoll aufgeräumt: Abgebrochene Downloads (z. B. Video vorgespult oder geschlossen) und „keine neue Schicht (layer_num 0)“ während der Druckvorbereitung werden nicht mehr als Fehler gemeldet.

## 3.55.1 – 17.12.2026

- Abbuchung: Die Druckdatei wird jetzt auch gefunden, wenn ihr Dateiname länger ist als der Name des Drucks (z. B. „Woven Planter“ und „Woven_Planter_-_Drain_Hole_and_Tray…“). Bisher wurde dann auf die Bambu-Cloud ausgewichen, die teils nur einen Bruchteil und das falsche Fach meldet.

## 3.55.0 – 16.12.2026

- Drucker → Drucke aufgeräumt: Suche mit Kachel-/Listen-Umschalter in einer Zeile, Quellen (Alle, Protokoll, Speicher, Cloud) als Chips mit Anzahl, darunter „Nicht abgerechnet“, Drucker und „Alle wählen“ klein in einer Zeile.
- Druck-Kacheln: Abgebrochen und Prozent stehen oben auf dem Bild, Drucker und Uhrzeit unter dem Namen, Namen zweizeilig. Fehlt das Vorschaubild, erscheint ein Platzhalter statt einer leeren Fläche.
- Die Anzeige „druckt · bereit“ steht jetzt auf allen Reitern gleich oben rechts, die Reiterleiste ist immer einzeilig.
- Zeitraffer: Synology-Ordner wie „@eaDir“ werden nicht mehr als Drucke angezeigt. Laufende und fertige Aufnahmen sind getrennt. Die Schichtzahl stimmt jetzt auch, wenn der Drucker sie erst später meldet (vorher z. B. „43/20“).

## 3.54.0 – 15.12.2026

- Abgebrochene Drucke: Kommt ein Druck nie richtig in Gang (z. B. weil das Filament in der Weiche stecken bleibt), wird jetzt nichts mehr abgebucht. Bisher konnte in diesem Fall das volle Gewicht des Drucks abgezogen werden.
- Claude kann Fehlbuchungen jetzt selbst zurückbuchen – wie „Zurückbuchen“ im Verlauf.
- Drucker: Die AMS starten jetzt immer eingeklappt. Aufgeklappte AMS klappen beim nächsten Öffnen wieder zu.
- Die Info-Spalte am Rand (Computer) startet ebenfalls immer eingeklappt.
- Lager: Logo für Eolas Prints.
- Lager: Die Gruppen (z. B. nach Marke) starten jetzt immer eingeklappt (bei einer Suche offen). Aufgeklappte Gruppen klappen beim nächsten Öffnen wieder zu.

## 3.53.0 – 15.12.2026

- Drucker bearbeiten: Mit dem Augen-Knopf neben dem Zugangscode lässt sich der gespeicherte Code anzeigen und mit dem Drucker vergleichen.

## 3.52.0 – 15.12.2026

- Schichtfotos: Liefert die Kamera einmal kein Bild, wird es kurz danach nachgeholt statt die Schicht auszulassen.
- Meldet ein Drucker keine neuen Schichten, macht SchichtLohn trotzdem jede Minute ein Bild – der Zeitraffer bleibt nicht bei einem Bild stehen.
- Warum Bilder fehlen (Kamera aus, Liveansicht am Drucker aus …), steht jetzt im Fehlerprotokoll.

## 3.51.0 – 15.12.2026

- Die Weboberfläche der Filamentwaage öffnet sich jetzt direkt in der App – auch unterwegs über Tailscale. SchichtLohn reicht sie dafür selbst durch, der Umweg über „Im Browser“ entfällt.

## 3.50.0 – 06.12.2026
- Rechner: Eine 3MF aus dem ModelBrowser lässt sich mit „In SL berechnen“ direkt übernehmen – Gewicht, Druckzeit und Farben stehen sofort im Rechner.

## 3.49.0 – 05.12.2026
- Düsenwerk holt sich die Drucker jetzt direkt aus SchichtLohn: Name, Modell, IP, Seriennummer und Zugangscode muss man dort nicht noch einmal eintragen.
- Die Zugangscodes gibt SchichtLohn dafür nur an die Werke im Heimnetz heraus (Adresse 192.168.1.43), sonst bleiben sie verborgen.

## 3.48.1 – 05.12.2026
- Update-Fenster: Gibt es noch kein neues Server-Paket (z. B. weil GitHub die gerade hochgeladene Version noch baut), bleibt das Fenster offen und erklärt das, statt sich nach dem Suchen einfach zu schließen.

## 3.48.0 – 05.12.2026
- Schutz für das Lager: „Daten übernehmen“ und „Umzug von einem anderen Server“ können ein volles Lager nicht mehr still durch eine leere oder viel kleinere Liste ersetzen. SchichtLohn sagt dann, wie viele Einträge verloren gingen, und fragt ausdrücklich nach.
- Wird trotzdem bestätigt, legt der Server vorher automatisch eine Sicherung „vor_ersetzen“ an.

## 3.47.0 – 05.12.2026
- Server-Update mit Fortschritt: Ein Fenster zeigt jetzt jeden Schritt (Version suchen, Herunterladen mit Prozent und MB, Entpacken, Neustart, Fertig) mit der Zeit je Schritt. So sieht man sofort, dass es losgeht und wo es gerade steht.
- Das Fenster lässt sich ausblenden, das Update läuft weiter. Tippen auf die Update-Zeile in den Einstellungen holt es zurück.
- Stil „Klar“: Der große Seitentitel ist wieder weg, damit Namen nicht doppelt dastehen.

## 3.46.0 – 05.12.2026
- Neues Aussehen „Klar“ (jetzt Standard): hell wie eine iPhone-App, im Dunkelmodus automatisch dunkel. Weiße, stark gerundete Karten, große Seitentitel und eine schwebende Leiste unten.
- Neuer Reiter „Statistik“: Erfolgsquote, Druckzeit, verbrauchtes Filament, Druckdauer, Material je Sorte, Drucke je Drucker und die letzten Drucke – für 7 Tage, 30 Tage, ein Jahr oder alles.
- Auf dem Handy stehen unten jetzt Heute, Drucker, Lager und Statistik, alles andere (auch Preise) unter „Mehr“.
- Das alte Aussehen gibt es weiter unter Einstellungen → Design → Stil.

## 3.45.0 – 04.12.2026
- Neu: Bambuddy kann das SchichtLohn-Lager direkt nutzen. In Bambuddy unter Spoolman als Adresse `http://sl.home:8093/spoolman` eintragen – Bambuddy sieht dann jede Spule aus dem Lager, ordnet sie den AMS-Fächern zu und bucht nach jedem Druck hier ab (steht unter „Zuletzt abgebucht“ mit „Bambuddy“).
- Wenn Bambuddy abbucht, in SchichtLohn die automatische Abbuchung ausschalten, sonst wird doppelt abgezogen.
- Lager, Rechner und Preise lassen sich in Bambuddy-SL einbetten (ohne eigene Kopfleiste).

## 3.44.0 – 04.12.2026
- Lager: Bambu-Lab-Spulen sehen jetzt aus wie die echten – mit Lochraster, eingeprägtem „Bambu Lab“ und Beschriftungsfeld (Material, Temperatur, Gewichtsskala). Es gibt „Bambu Lab transparent“, „Bambu Lab weiß“ und „Bambu Lab dunkel (HT)“; die dunkle kommt automatisch bei Filament, das heißer als 65 °C getrocknet wird.
- Lager: Refills haben ein kleines Refill-Bild neben der Spule und ein blaues Schild, die kleinen Rollen zeigen den Füllstand als Balken.
- Bambu-Farben stehen jetzt immer englisch mit deutschem Namen dahinter.
- Die Waage zeichnet die hellen Bambu-Spulen so, wie du es in den Einstellungen gewählt hast.

## 3.43.1 – 03.12.2026
- Behoben: „Zuletzt abgebucht“ im Reiter Drucker war auf dem Handy völlig übereinandergeschoben. Die Liste steht wieder sauber untereinander; auf dem Handy steht die Sorte oben, Menge, Restbestand und „Zurückbuchen“ darunter.

## 3.43.0 – 03.12.2026
- Sorten bearbeiten: neues Feld „Studio-Profil“ unter „Weitere Angaben“. Dort wählst du eins deiner eigenen Filamentprofile aus Bambu Studio, zum Beispiel „Flashforge PLA Pro“. SL trägt die Rollen dann mit diesem Profil statt „Generic PLA“ in den Filament Manager ein. In Studio und in der Bambu-App passen Profil und Rolle damit zusammen, und am Drucker wählst du einfach dasselbe Profil.

## 3.42.0 – 02.12.2026
- Verbrauch: neuer Bereich „Reicht noch“. Aus dem Verbrauch der letzten 90 Tage rechnet SL hoch, wie lange der Bestand jeder Sorte noch reicht. Die knappsten stehen oben.
- Einkaufsliste: Wählst du oben einen Shop, kommen mit „Alle in den Warenkorb“ alle Sorten dieses Shops auf einmal in den Warenkorb.

## 3.41.0 – 02.12.2026
- Neu im Lager: „Abgleich“ vergleicht alle Rechnungen mit dem Lager. Er zeigt, was gekauft wurde, aber fehlt, Posten ohne Farbe und Sorten mit weniger Rollen als gekauft. Pro Posten: „Ist da“ (ins Lager übernehmen), „Verbraucht“ oder ausblenden.
- Notizen: neue Notiz direkt im Sortenfenster. Offene Notizen zur Sorte stehen dort oben.
- Neu im Lager: „Notizen“ für freie Erinnerungen, auch zu einer Sorte. Rollen mit Prüf-Vermerk stehen gleich mit drin.
- Einkaufsliste übersichtlicher: „Leer“ und „Fast leer“ getrennt, eine Zeile pro Sorte, „Kaufen“ klappt die Shops mit Preisen auf.

## 3.40.1 – 01.12.2026
- Bambu-Rechnungen von 2023 und Anfang 2024 werden richtig gelesen. Dort steht die Farbe hinten („Refill / 1kg / Matte Lemon Yellow“), bisher wurde „Filament with spool“ als Farbe genommen. Der Abgleich Rechnungen ↔ Lager ordnet diese Rollen jetzt ihrer Sorte zu. Am Bestand ändert sich nichts.

## 3.40.0 – 01.12.2026
- Die Waage kann eine Sorte jetzt direkt auf die Einkaufsliste setzen, wenn eine Rolle fast leer ist.
- Im Lager steht bei Sorten mit anderem Namen auf der Rolle ein kleines Schildchen, z. B. „PolyTerra“ bei Panchroma Matte.
- Die Einstellungen zeigen gleich die Kacheln, ohne dass vorher kurz die lange Liste aufblitzt.

## 3.39.3 – 29.11.2026
- Handy-Meldungen gehen nicht mehr an Alexa-Geräte. Stand in den Home-Assistant-Einstellungen bei „Benachrichtigungen“ ein Echo (alexa_media…) oder der Sammeldienst notify.notify, hat der Echo jede Meldung laut vorgelesen – auch nachts. Ansagen kommen nur noch über die Alexa-Einstellungen von SchichtLohn, mit Ruhezeit.

## 3.39.2 – 29.11.2026
- Alexa spricht nicht mehr ungefragt in der Ruhezeit. Meldungen wie „Filament wird knapp“ oder „Fach nicht zugeordnet“ gingen per WhatsApp ans Meldewerk, und das Meldewerk hat sie selbst vorgelesen – an der Ruhezeit von SchichtLohn vorbei. Sind die Alexa-Ansagen in SchichtLohn eingerichtet, sagt jetzt nur noch SchichtLohn an.

## 3.39.1 – 29.11.2026
- 1,1-kg-Rollen gibt es nur noch bei Jayo. Steht bei einem anderen Hersteller „1,1 kg“ im Rechnungstitel (z. B. bei Extrudr), wird die Rolle als 1 kg eingetragen.
- Einmalige Korrektur: Sorten anderer Hersteller, die schon mit 1,1 kg im Lager standen, haben jetzt 1 kg. Der Kilopreis aus der Rechnung wird dabei mit umgerechnet.

## 3.39.0 – 29.11.2026
- Käufe über das Amazon-Konto deiner Freundin nachgetragen (einmalig, kurz nach dem Start): Filaxix PETG-GF Schwarz +15, TINMORRY GF Wasserblau, Grau und Beige je +2, eSUN PLA+ Rot und Beige je +1, Jayo PETG Transparent +2, Sunlu PETG Schwarz +1. Neu angelegt: eSUN Matt PLA Hell-Khaki, ERYONE, eSUN, Sunlu und Geeetech PETG/PLA+ Weiß. Alles ist gelb mit „Prüfen“ markiert.

## 3.38.2 – 29.11.2026
- Update-Hinweis erst, wenn die neue Version wirklich installiert werden kann. Bis dahin steht in den Einstellungen „wird noch gebaut, gleich verfügbar“.

## 3.38.1 – 29.11.2026
- Neu bei den Leerspulen: „Filaxix Pappspule“ mit 146 g. Sie steht beim Wiegen in der Auswahl, und Filaxix-Sorten rechnen automatisch mit 146 g leerem Spulengewicht.

## 3.38.0 – 29.11.2026
- Neu: Bambu-Rollen direkt von der Waage anlegen. Liegt eine Bambu-Lab-Rolle auf, die noch keiner Sorte gehört, legt „Aus dem Chip anlegen“ die Sorte mit Material, Farbname, Artikelnummer und Gewicht vom Chip an. Gibt es die Sorte schon, bekommt sie nur die Rolle dazu. Danach erkennt die Waage die Rolle beim Auflegen.

## 3.37.2 – 29.11.2026
- Rechnungen ins Lager: weitere Farbnamen werden erkannt (z. B. Apricot, Oliv, Salbei, Koralle).

## 3.37.1 – 29.11.2026
- Rechnungen ins Lager: Farbnamen sauberer erkannt (ohne „3D Drucker Filament“), Rechner und anderes Zubehör werden nicht mehr für Filament gehalten.

## 3.37.0 – 29.11.2026
- Neu: Rechnungen kommen automatisch ins Lager. Bei jeder neuen Rechnung (Bambu Lab, Amazon, AliExpress, PDF anderer Shops) erkennt SchichtLohn die Filamente: Gekaufte Spulen werden der passenden Sorte zugebucht (mit aktuellem Preis), unbekannte Sorten werden neu angelegt. Posten ohne erkennbare Farbe bleiben draußen. Abschaltbar unter Einstellungen → Zusatzfunktionen → „Rechnungen ins Lager“.
- Neu: Markierung „Prüfen“ im Lager. Sorten, die aus einer Rechnung übernommen wurden, sind gelb markiert. Im Bearbeiten-Fenster steht, woher sie kommen; mit „Geprüft“ verschwindet die Markierung.
- Extrudr-Sorten zeigen jetzt die FD3D-Rolle.

## 3.36.3 – 28.11.2026
- Weiter aufgeräumt: Drucker, Waagen, Preisvergleich, Rechnungen und Druckwerte liegen jetzt in eigenen Teilen. Für dich ändert sich nichts.

## 3.36.2 – 28.11.2026
- Intern aufgeräumt: Der Server ist jetzt in mehrere Teile aufgeteilt (Grundlage, Einstellungen, Etikett-Leser, Meldungen). Für dich ändert sich nichts – künftige Änderungen werden dadurch sicherer.

## 3.36.1 – 28.11.2026
- Behoben: Greifen mehrere Geräte gleichzeitig aufs Lager zu (Waage, iPhone, Mac, Drucker), konnte der Server vereinzelt mit „Serverfehler“ antworten und das Lager kurz nicht laden. Gefunden hat das das neue Fehlerprotokoll.

## 3.36.0 – 28.11.2026
- Neu: automatische Sicherung. Jede Nacht um 3 Uhr sichert der Server das ganze Lager mit allen Einstellungen, Drucken und Verbrauch auf die NAS. Die letzten 30 Sicherungen bleiben erhalten. Unter Einstellungen → System → Daten und Sicherung siehst du, wann zuletzt gesichert wurde, kannst sofort sichern oder einen älteren Stand zurückspielen – der jetzige Stand wird vorher noch einmal gesichert.
- Neu: Fehlerprotokoll unter Einstellungen → System. Was im Hintergrund schiefgeht (Bambu-Cloud, NAS, Meldungen, Preise, Home Assistant), steht jetzt dort – gleiche Fehler zusammengefasst, mit Uhrzeit und Anzahl.
- Vor jedem Update prüft ein Selbsttest, ob Server und App sauber starten. Erst dann wird die neue Version gebaut.

## 3.35.0 – 28.11.2026
- Neu im Reiter Drucker: „Zeitraffer“. Alle Drucke mit Schichtfotos von der NAS – laufende mit Fortschritt, fertige mit Video. Antippen zeigt das Video, mit dem Regler blätterst du Schicht für Schicht durch die Bilder; Speichern, Teilen und Löschen direkt dort. Fehlt bei einem Druck das Video, lässt es sich nachträglich bauen.

## 3.34.0 – 28.11.2026
- Neues Spulenbild „Geeetech“: schwarz mit Carbon-Muster und zwei ovalen Aussparungen. Geeetech-Sorten und die Geeetech-Leerspule bekommen es automatisch.
- Waage: Die Weboberfläche öffnet sich jetzt in einem eigenen Fenster mit „‹ Zurück“-Knopf – auch in der iPhone-App kommst du so wieder zu SchichtLohn.

## 3.33.0 – 28.11.2026
- Leere Spulen: nur noch eine Liste. Jede Spule erscheint beim Wiegen an der Waage und im Fach-Fenster. Unter „Standard für Hersteller“ legst du fest, dass ihr Gewicht automatisch für alle Sorten dieses Herstellers gilt – das ersetzt das frühere „Leergewicht je Hersteller“. Bisherige Einträge werden übernommen.

## 3.32.0 – 28.11.2026
- Herausgenommene Rollen merkt sich SchichtLohn jetzt dauerhaft (auch nach einem Neustart), ohne Zeitgrenze. Steckt dieselbe Sorte wieder in einem Fach und ist genau eine Rolle gemerkt, wandert sie automatisch mit. Bei mehreren wählst du im Fach-Fenster unter „Herausgenommene Rollen dieser Sorte“, welche drinsteckt – oder lässt eine mit ✕ vergessen.

## 3.31.0 – 28.11.2026
- Umgesteckte Rollen: Nimmst du eine Rolle aus einem Fach und steckst dieselbe Sorte innerhalb von 3 Stunden in ein anderes Fach (auch an einem anderen Drucker), nimmt SchichtLohn das eingetragene Gewicht mit.
- Lager: ein Füllstands-Balken je Rolle, Rollen im Drucker mit Ort (z. B. „H2C B1“).
- Drucker: zugeklappte AMS-Zeile mit einem Balken je Rolle, nach Einheit gruppiert.

## 3.30.2 – 28.11.2026
- Schichtfotos funktionieren jetzt wirklich: Ein Fehler („'Drucker' object has no attribute 'get'“) hat bisher jedes Foto verhindert.
- Die Druckvorschau auf der Druckerkarte verschwindet nicht mehr nach einer Weile: Der Server holt das Bild einmal und hält es selbst vor, statt den nur kurz gültigen Cloud-Link weiterzugeben.

## 3.30.1 – 28.11.2026
- Druckerkarte: Während eines Drucks zeigt das Bild links das, was gerade gedruckt wird (Vorschau des laufenden Auftrags aus der Bambu-Cloud), nicht mehr das Bild eines früheren Drucks. Ohne Druck steht dort das Foto des Druckers.

## 3.30.0 – 28.11.2026
- Neu: Schichtfotos. Bei jedem Schichtwechsel macht SchichtLohn ein Bild aus der Druckerkamera – der Drucker hält dafür nicht an und der Druckkopf fährt nicht weg. Nach dem Druck wird aus den Bildern ein Zeitraffer-Video.
- Ein- und ausschalten unter Einstellungen → Zusatzfunktionen („Schichtfotos“). Bilder und Videos landen auf der NAS (Ordner „Schichtfotos“) und bleiben alle erhalten. Ist die NAS mal nicht erreichbar, speichert der Server sie zwischen und schiebt sie später rüber.

## 3.29.0 – 27.11.2026
- Druckerübersicht aufgeräumt: kompaktere Karten, kleinere Knöpfe, der Fortschrittsbalken geht über die ganze Breite. Der Notaus-Knopf ist nur noch rot, während gedruckt wird.
- Jede AMS-Einheit zeigt jetzt ihr Bild (AMS, AMS lite, AMS 2 Pro, AMS HT) – das Originalfoto aus dem Bambu-Store, sonst eine Zeichnung. Zugeklappt siehst du die Modelle klein nebeneinander, z. B. „AMS 2 Pro ×4“.

## 3.28.0 – 27.11.2026
- Alexa-Ansagen: neue Ruhezeit. Du trägst selbst ein, von wann bis wann Alexa nichts sagt (auch über Mitternacht), und wählst die Tage. WhatsApp-Meldungen kommen trotzdem, Probe-Ansagen gehen immer.

## 3.27.1 – 27.11.2026
- Steckt dieselbe Sorte in zwei Druckern, bekommt die neu eingelegte Rolle nicht mehr den angebrochenen Rest der anderen Rolle angezeigt: Die zuerst eingelegte Rolle behält den Rest, die neue zählt als volle Rolle.

## 3.27.0 – 27.11.2026
- Neue Karte „Alexa-Ansagen“ unter WhatsApp: Du stellst selbst ein, wann Alexa einen Druck ansagt (Start, gleich fertig, Pause, fertig, Abbruch, Fehler, Fortschritt) – unabhängig von den WhatsApp-Meldungen.
- Jeden Ansagetext kannst du selbst schreiben, mit Platzhaltern für Drucker, Datei, Prozent, Restzeit und Uhrzeit. Mit „Probe-Ansage“ hörst du ihn gleich auf dem Echo.
- „Nur ansagen, wenn jemand daheim ist“: Personen aus Home Assistant wählen – ist keiner zu Hause, bleibt Alexa still.

## 3.26.2 – 27.11.2026
- Neue Kachel „+ Leer Spule“ im Fenster „Filament bearbeiten“: Name, Leergewicht und Aussehen eingeben, speichern – die Spule steht sofort in der Liste und ist gleich ausgewählt.

## 3.26.1 – 27.11.2026
- Die gewählte Leerspule gilt nur noch für die angebrochene Rolle: Volle Refills werden im Lager weiter als Refill gezeichnet, erst eine angebrochene Rolle erscheint auf ihrer Spule (z. B. Marswork).

## 3.26.0 – 26.11.2026
- Leerspule als Bildkacheln: Im Fenster „Filament bearbeiten“ wählst du die Spule, auf der das Filament steckt, mit Bild. Die Rolle oben zeigt sofort die gewählte Spule.
- Im Lager wird jede Sorte jetzt auf der Spule gezeichnet, auf der sie wirklich steckt (z. B. Refill auf der Marswork-Spule).
- Neue Spulen-Grafik „Marswork“ (hell, gelocht, sechs Schlitze).
- In den Einstellungen (Lager → Leere Spulen → Zur Auswahl beim Wiegen) kannst du je Spule wählen, wie sie gezeichnet wird.

## 3.25.0 – 26.11.2026
- „Filament bearbeiten“ neu aufgeräumt: oben die Rolle mit Name und Bestand, darunter Abschnitte (Sorte, Farbe, Besonderheiten, Bestand, Drucken, Druckprofil, Weitere Angaben). Jede Angabe ist eine gleich große Kachel, Auswahlknöpfe liegen in einem festen Raster.
- Neu im Bestand: Leerspule aus der Liste wählen (z. B. Marswork, Bambu Lab, eSun Pappe) – das Leergewicht wird dabei eingetragen.

## 3.24.0 – 26.11.2026
- Leere Spule je NFC-Chip: Wählst du an der Waage die Leerspule für eine Rolle mit Chip, merkt sich SchichtLohn das. Beim nächsten Auflegen nimmt die Waage automatisch die richtige Spule, und „Spule erkannt“ rechnet hier genauso. „Automatisch“ an der Waage hebt es wieder auf (braucht Waagen-Firmware 2.30.0).

## 3.23.0 – 26.11.2026
- Neu: Leere Spule beim Wiegen auswählen. Statt die Leerspule fest an eine Sorte zu binden, wählst du jetzt beim Wiegen, auf welcher Spule das Filament steckt – z. B. ein eSun-Refill mal auf der Marswork-, mal auf der Bambu-Spule.
- Im Fach-Fenster („Von der Waage“) gibt es dafür die Auswahl „Leere Spule“; die Gramm werden sofort neu gerechnet.
- Die Liste pflegst du unter Einstellungen → Lager & Filament → Leere Spulen → „Zur Auswahl beim Wiegen“. Vorbelegt: Bambu Lab Mehrwegspule (250 g), Bambu Lab HT-Spule (216 g), Marswork Mehrwegspule (200 g), Polymaker Pappspule (140 g).
- Die Waage holt sich dieselbe Liste und kann eine aufgelegte leere Spule direkt wiegen und hier speichern (braucht Waagen-Firmware 2.29.0).

## 3.22.0 – 24.11.2026
- Rechnungen: Der Server holt neue Bestellmails (Bambu Lab, Amazon, AliExpress) und Erstattungen jetzt selbst alle 5 Minuten aus Home Assistant ab – auch wenn die Rechnungen-Karte nicht geöffnet ist und SchichtLohn nicht mehr in Home Assistant läuft.

## 3.21.2 – 23.11.2026
- Warenkorb: mehrere Sorten auf einmal wählen („Sorte wählen“) und mit „Alles in den Bambu-Shop“ gemeinsam in den Warenkorb legen. Jede Sorte zeigt ihr Produktbild aus dem Bambu-Shop, die Bambu-Abschnitte das Bambu-Lab-Logo.

## 3.21.1 – 23.11.2026
- Einkaufsliste: Der Bambu-Shop wird jetzt langsamer eingelesen, damit er nicht abblockt. Was einmal nicht lädt, bleibt vom letzten Mal erhalten.

## 3.21.0 – 23.11.2026
- Neu: Warenkorb. Im Lager gibt es neben „Einkaufsliste“ den Knopf „Warenkorb“. Auf die Liste kommen Sorten unter dem Mindestbestand (einstellbar, Standard 1 Rolle), Sorten, die du beim Bearbeiten mit „Nachkaufen“ markierst, und auf Wunsch Bambu-Farben, die du noch gar nicht hast.
- Die Liste ist nach Shops getrennt – Bambu Lab, Amazon, 3DJake und Tinmorry. Der Shop kommt von deinem letzten Kauf, du kannst ihn pro Sorte ändern.
- Amazon und Tinmorry: ein Tipp legt alles direkt in den Warenkorb (bei Amazon einmal pro Sorte den Artikel-Link einfügen). Bambu Lab und 3DJake: Shop öffnen und dort auf das neue Lesezeichen „SL → Warenkorb“ tippen. Bestellen machst du weiterhin selbst.
- Der Server liest dafür zweimal am Tag den Bambu-Shop ein (welche Farben es gibt und was gerade vorrätig ist).

## 3.20.3 – 23.11.2026
- Neue Bambu-Lab-Rollen werden automatisch zweisprachig angezeigt (Englisch fett, Deutsch klein dahinter) – egal ob du die Farbe auf Deutsch oder Englisch einträgst. An der Sorte selbst ändert sich nichts.

## 3.20.2 – 23.11.2026
- Bambu-Lab-Farben stehen im Lager jetzt zweisprachig: der englische Name fett, der deutsche klein und blasser dahinter (z. B. **Bone White** Knochenweiß). Die Sorten selbst bleiben unverändert.

## 3.20.1 – 23.11.2026
- Das SchichtRadar ist entfernt. Drucker, Licht und Kamera findest du wie gewohnt in der Druckerübersicht.

## 3.20.0 – 23.11.2026
- Neu: Snapmaker U1. Unter Einstellungen → Drucker gibt es „Snapmaker U1“ – nur die IP-Adresse eintragen, eine Seriennummer oder Cloud braucht es nicht.
- Die vier Druckköpfe erscheinen im Lager, in der Druckerübersicht und im SchichtRadar als „Kopf 1–4“, mit Material und Farbe vom Spulen-Chip bzw. vom Display.
- Nach jedem Druck (auch bei Abbruch) bucht SchichtLohn die Gramm aus der Druckdatei von Snapmaker Orca ab; Vorschaubild, Temperaturen aller vier Köpfe und Kamerabild sind dabei.

## 3.19.2 – 22.11.2026
- Abgebrochene Drucke werden jetzt sicher als „Druck abgebrochen“ erkannt – auch wenn der Drucker (z. B. der H2C) beim Abbrechen „fertig“ meldet oder direkt in den Ruhezustand springt. Abgebucht wird dann nur der Teil, der wirklich gedruckt wurde.

## 3.19.1 – 22.11.2026
- WhatsApp hat jetzt eine eigene Auswahl wie Telegram: Fortschritt, „Gleich fertig“, welche Ereignisse gemeldet werden und ob ein Kamerabild mitkommt. So kann zum Beispiel Telegram jeden Fortschritt melden und WhatsApp nur, wenn ein Druck fertig ist.
- Was du bei WhatsApp noch nicht eingestellt hast, übernimmt es von Telegram.

## 3.19.0 – 22.11.2026
- Neu: Meldungen auch per WhatsApp. Unter Einstellungen → Meldungen gibt es die Karte „WhatsApp“ – Adresse und Schlüssel vom Meldewerk eintragen, „Verbinden“ tippen, fertig.
- Per WhatsApp kommt dasselbe wie bei Telegram: Druck gestartet, Fortschritt, gleich fertig, pausiert, fertig, abgebrochen, Fehler und die Meldung nach der Abbuchung – auf Wunsch mit Kamerabild. Die Auswahl gilt für Telegram und WhatsApp gemeinsam.
- Werke-Startseite: neue Kachel „Meldewerk“.

## 3.18.0 – 22.11.2026
- Einstellungen neu: eine ruhige Liste wie in der Bambu-App, rechts in jeder Zeile gleich der wichtigste Wert – Drucker online, Strompreis, Stundensatz, Aufschlag, Server und Zugänge.
- Gibt es eine neue Version, steht ganz oben „Update verfügbar“ mit Knopf „Aktualisieren“. Der Server holt sich die neue Version dann selbst und startet neu (dafür braucht er Zugriff auf Docker; sonst zeigt der Knopf, wie es in Schaltwerk geht).
- Leiste unten: Der Reiter „Mehr“ hat jetzt ein Symbol im selben Streifen-Stil wie die anderen, und die Beschriftung springt beim Antippen nicht mehr nach unten. Auch im Mehr-Fenster haben alle Kacheln die Streifen-Symbole.

## 3.17.20 – 22.11.2026
- Preise: Neue Zeile „Bild“ unter den Filtern – wahlweise das Produktfoto aus dem Shop oder die Spule der Marke wie im Lager. Die Wahl gilt auf allen Geräten.

## 3.17.19 – 22.11.2026
- Preise: Ohne Produktfoto zeigt jede Karte jetzt die Spule der Marke wie im Lager – Bambu Lab klar, Sunlu mit Lochplatte, Tinmorry geschlitzt, Polymaker aus Pappe, Refills als Rolle. Die Spulen-Einstellungen je Marke gelten auch hier.
- Sunlu, Tinmorry, Polymaker, Filaxix und FD3D bekommen ihre Spule jetzt auch ohne eigene Einstellung.

## 3.17.18 – 22.11.2026
- Preise: Die Suche bei eBay und AliExpress zeigt jetzt nur noch Filament. Klingen, Düsen, Schlauchverbinder und anderes Zubehör fallen raus.
- Zubehör lässt sich gezielt suchen: unter „Art“ auf „Zubehör“ tippen. Dann gibt es den Preis statt €/kg.
- Die Shop-Angebote stehen jetzt oben, eBay und AliExpress darunter. Der Materialfilter gilt auch für eBay und AliExpress.

## 3.17.17 – 22.11.2026
- Preise im neuen Look: Jede Sorte ist jetzt eine Karte mit großem Produktbild, Marke und Packungsgröße, dem Preis je kg groß und darunter Preis und Shop. Rabatte und „im Lager“ stehen als Schild auf dem Bild. „weitere Shops“ klappt die übrigen Angebote auf.
- Die Startseite zeigt je Material die günstigsten Spulen als Karten, eBay und AliExpress erscheinen ebenfalls als Karten.
- Produktbilder kommen ab dem nächsten täglichen Preisabruf dazu, bis dahin steht die Spule in der passenden Farbe da.
- Neu in der Preisliste: der Bambu Lab Store.

## 3.17.16 – 22.11.2026
- Einstellungen weiter aufgeräumt: Bambu- und Creality-Cloud stehen jetzt unter Drucker, die Waagen-Adresse unter Lager & Filament, „Home Assistant verbinden“ (nur für diesen Browser) unter System.
- Zugänge enthält nur noch Server-Schlüssel, Claude und eBay/AliExpress. Die Liste „Alles auf einen Blick“ springt beim Antippen direkt in den richtigen Bereich.
- Die Zeile „Home Assistant“ in der Liste führt jetzt zu den Meldungen statt zur falschen Verbindung.

## 3.17.15 – 22.11.2026
- Einstellungen aufgeräumt: „Lager & Filament“ ist jetzt in Anzeige im Lager, Warnungen, Leere Spulen und Spulen-Etiketten aufgeteilt. Die Lager-Werte speichern sich sofort, der Knopf „Übernehmen“ ist weg.
- „Materialien“ steht jetzt unter Kalkulation, weil sie nur der Rechner braucht.
- Aussehen: Oben nur noch Stil, Hell/Dunkel und Akzentfarbe, der Rest steckt unter „Feinheiten“. Reiter und Zusatzfunktionen stehen zusammen in einer Karte.

## 3.17.14 – 21.11.2026
- Etikett drucken: Im Etikett-Fenster lässt sich der Etikettendrucker wieder auswählen, auch neue wie der Phomemo M220. Ohne Auswahl druckt SchichtLohn auf dem Standard-Drucker aus Mehr → Etikettendrucker statt immer auf dem M20 Pro.

## 3.17.13 – 19.11.2026
- Neuer Design-Stil „Slicer“ (nach Vorbild von PancakeSlicer): ruhige Grafitflächen mit grünem Akzent, Seitenleiste links mit Logo, Bereichen und Lagerstand. Auswahlknöpfe (z. B. „Einfach/Ausführlich“, „Freundschaft/Normal/Gut verdienen“) erscheinen als Karten, die gewählte ist grün umrandet. Einstellen unter Einstellungen → Design → Stil, hell und dunkel möglich. Dein bisheriger Stil bleibt unverändert.

## 3.17.12 – 15.11.2026
- Preisvergleich: Ein kurzer Netzaussetzer bricht den Abruf nicht mehr ab. SchichtLohn versucht es zweimal erneut und macht dann mit der nächsten Sorte weiter. Erst wenn das Netz länger weg ist, wird der Händler für diesen Lauf ausgelassen.
- AliExpress findet mehr: Gesucht wird jetzt mit englischen Farbnamen. Findet sich nichts, schaut SchichtLohn alle Angebote der Marke mit diesem Material durch und sucht dort die passende Farbe.
- Einstellungen neu geordnet: neuer Bereich „Zugänge“ mit allem, was der Server braucht, auf einen Blick.

## 3.17.11 – 14.11.2026
- Kamera: Kommt kein Bild, steht jetzt im Kamerafeld, warum (z. B. Drucker nicht erreichbar, Zugangscode abgelehnt, IP fehlt, „LAN-Modus Liveansicht“ aus) – statt endlos „Kamera wird verbunden …“.
- Enthält auch alle Verbesserungen aus 3.17.10.

## 3.17.10 – 14.11.2026
- Kopfleiste auf dem Handy aufgeräumt: Suche und Bambu-Knopf sind gleich hohe, runde Felder, die Leiste hat eine feine Trennlinie und wird beim Scrollen leicht durchscheinend.
- Fehler behoben: Das Menü auf dem Handy schloss nach der Auswahl nicht – man musste zweimal tippen.
- Kamera zuverlässiger: Der Server wartet beim Verbinden länger aufs erste Bild, verbindet von selbst neu, wenn das Bild einfriert, und die App versucht nach einem Aussetzer wieder Live statt dauerhaft nur Einzelbilder zu holen.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.9 – 14.11.2026
- Reiter „Drucker“ neu gestaltet: Jeder Drucker hat eine eigene Karte mit farbigem Zustand (Druckt, Bereit, Pausiert, Offline), großem Fortschrittsbalken mit Restzeit und Fertig-Uhrzeit, Schicht-Anzeige und einem Fortschrittsring ums Vorschaubild.
- AMS übersichtlicher: größere Rollen, Füllstand in der Filamentfarbe, „aktiv“ am Fach, aus dem gerade gedruckt wird, und die Luftfeuchte je AMS.
- Neu: Knopf für das Druckerlicht (an/aus) direkt an jedem Drucker.
- Neu: Vollbild-Knopf im Kamerabild.
- Fehler behoben: Die Kamera wurde nach dem Laden nach ein paar Sekunden wieder schwarz.
- Server-Änderung (für Licht und Schicht-Anzeige): Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.8 – 13.11.2026
- Neu: Leere-Platte-Prüfung im Reiter „Drucker“. Kamera aufklappen, „Leere Platte merken“ tippen – danach prüft SchichtLohn im Leerlauf alle paar Minuten, ob die Druckplatte frei ist, und zeigt neben dem Drucker „Platte frei“ oder „Platte belegt“.
- Für verschiedenes Licht oder andere Platten einfach mehrere Bilder merken (bis zu 6). Bei ausgeschaltetem Licht wird nicht geprüft.
- Braucht IP-Adresse und Zugangscode des Druckers (wie die Kamera).
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.7 – 13.11.2026
- Genauere Abbuchung: Bei mehreren gleichen Rollen im AMS (z. B. zweimal schwarzes PLA) wird jetzt die Rolle abgebucht, aus der der Drucker wirklich gedruckt hat. SchichtLohn nutzt dafür die Fach-Zuordnung, die der Drucker selbst meldet, und schätzt nur noch, wenn sie fehlt oder nicht passt.
- SchichtRadar zeigt mehr Arbeitsschritte auf Deutsch, z. B. „Pause: Schrittverlust“, „Bett kühlt ab“ oder „Kalibrierlinien werden gedruckt“, statt englischer Fachbegriffe.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.6 – 12.11.2026
- Verpasste Drucke findet SchichtLohn jetzt auch im Speicher der Drucker – also auch Drucke, die aus Bambu Studio übers Heimnetz kamen und darum nicht in der Bambu-Druckhistorie stehen. Weil eine Datei im Speicher nicht heißt, dass sie gedruckt wurde, sind diese nicht vorausgewählt.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.5 – 12.11.2026
- Verpasste Drucke nachbuchen: SchichtLohn kann Drucke, die nicht abgebucht wurden (z. B. während die Bambu-Cloud gesperrt war), aus der Bambu-Druckhistorie holen und mit der richtigen Uhrzeit nachbuchen. Was schon gebucht ist, wird nicht doppelt gebucht.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.4 – 12.11.2026
- Fehler behoben: Nach einer neuen Anmeldung bei der Bambu-Cloud konnte SchichtLohn keine Verbindung mehr zu den Druckern aufbauen – Drucke wurden dann nicht abgebucht. Die Anmeldung behält jetzt die Konto-Kennung, und wenn die Cloud trotzdem nicht will, verbindet sich SchichtLohn übers Heimnetz (IP-Adresse und Zugangscode).
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.3 – 12.11.2026
- Bambu-Cloud geht wieder: Bambu blockiert seit dem 10.11. alle Programme, die sich als Bambu-Slicer ausgeben. SchichtLohn meldet sich jetzt mit eigenem Namen an – Anmeldung, Druckhistorie und Filament Manager funktionieren wieder.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.2 – 12.11.2026
- Wenn die Bambu-Cloud SchichtLohn gerade blockiert (Schutzsperre), steht beim Filament Manager jetzt ein verständlicher Satz statt Webseiten-Code.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.1 – 11.11.2026
- Fehler behoben: Drucker, die im Leerlauf lange nichts melden (z. B. die H2C über die Bambu-Cloud), wurden alle paar Minuten getrennt und neu verbunden. SchichtLohn fragt jetzt nach einer Minute Stille selbst nach.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.17.0 – 11.11.2026
- SchichtRadar läuft jetzt ohne Home Assistant: Temperaturen (Düsen, Bett, Druckraum), Lüfter, Fortschritt, Schichten, AMS mit Feuchte und Trocknung, Tür, Licht und Kosten kommen direkt aus der eigenen Verbindung von SchichtLohn zu den Druckern. Die Bambu-Lab-Integration in Home Assistant wird dafür nicht mehr gebraucht.
- Kamera direkt vom Drucker: A1 und P1 über den Kamera-Anschluss im Heimnetz, X1 und H2 über den Videostrom. Dafür müssen IP-Adresse und Zugangscode des Druckers in SchichtLohn eingetragen sein; bei X1 und H2 am Drucker „LAN-Modus Liveansicht“ einschalten.
- Temperaturverlauf im Radar kommt jetzt aus SchichtLohn selbst (bis 24 Stunden, nach einem Neustart beginnt er neu).
- Vorschaubild des laufenden Drucks kommt aus der Druckdatei auf dem Drucker.
- Strom-Steckdosen für die Druckkosten liest SchichtLohn weiter aus Home Assistant, wenn es erreichbar ist.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.16.0 – 08.11.2026
- Neu: SchichtRadar – Live-Übersicht aller Bambu-Drucker auf einer Seite (…/app/radar.html). Kamera, Fortschritt, Düsen, AMS mit Feuchte, Temperaturverlauf, Lüfter und Licht.
- Kosten des laufenden Drucks live: Filament mit den Preisen aus deinem Lager, Strom über die Steckdose des Druckers.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.12 – 08.11.2026
- Unter „Zuletzt abgebucht“ hat jede Abbuchung jetzt einen Knopf „Zurückbuchen“. Ein Tipp fragt nach, der zweite schreibt die Gramm wieder gut. Schon zurückgebuchte Posten sind als „zurückgebucht“ markiert.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.11 – 08.11.2026
- Rückbuchung: Eine versehentlich abgebuchte Menge lässt sich jetzt wieder gutschreiben (landet auf dem angebrochenen Rest, mit Eintrag im Verlauf).
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.10 – 08.11.2026
- Fehler behoben: Bei einer Kalibrierung (z. B. der Kamera-Kalibrierung am H2) hat SchichtLohn fälschlich Filament abgebucht – teils die Gramm des vorherigen Drucks. Kalibrier- und Wartungsläufe buchen jetzt nichts mehr ab.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.9 – 08.11.2026
- Fach-Bindung: Jede Rolle wird jetzt einzeln an die Bambu-Cloud gemeldet (wie Bambu Studio). Vorher blieb bei vielen Fächern auf einen Schlag nur eine pro AMS hängen.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.8 – 08.11.2026
- Interne Rückleseprüfung für die Fach-Bindung. Für dich ändert sich nichts.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.7 – 08.11.2026
- Fach-Bindung im Filament Manager läuft jetzt sauber: Ein Fach gilt erst als gebunden, wenn die Bambu-Cloud es bestätigt. So landet jede Fremdrolle verlässlich am richtigen AMS-Fach in Bambu Studio und der Handy-App.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.6 – 08.11.2026
- Interne Prüfausgabe für die Fach-Bindung im Filament Manager. Für dich ändert sich nichts.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.5 – 08.11.2026
- Filament Manager: Rollen hängen jetzt am richtigen AMS-Fach. In Bambu Studio und der Handy-App steht die Fremdrolle damit am passenden Fach des Druckers, nicht mehr nur lose in der Liste.
- Läuft über die normale Bambu-Cloud, nichts wird am Drucker umgestellt. Rollen mit Bambu-Chip macht Bambu weiter selbst.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.4 – 08.11.2026
- Vorbereitung: SchichtLohn liest jetzt die Modul-Liste der Drucker aus (für den nächsten Schritt im Filament Manager). Für dich ändert sich nichts Sichtbares.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.3 – 08.11.2026
- „Ins Fach am Drucker schreiben“ gibt es nur noch bei Druckern, die im Heimnetz (LAN-Modus) verbunden sind. Über die Bambu-Cloud lehnt die Drucker-Firmware solche Befehle ab und meldete am Drucker „Überprüfung des MQTT-Befehls fehlgeschlagen“ – das kommt jetzt nicht mehr vor. Stattdessen steht dort ein Hinweis.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.2 – 08.11.2026
- AMS-Ansicht: Statt „? g“ steht bei Fächern ohne eingetragene Rolle jetzt ein Schätzwert aus dem Lager („≈ 420 g“) mit Füllbalken – derselbe Wert, der an Bambu Studio geht. Tippen aufs Fach zum Wiegen oder Eintragen macht ihn genau.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.1 – 08.11.2026
- Filament Manager: Fächer, bei denen noch keine Rolle mit Gramm eingetragen ist, kommen jetzt auch rein – mit einem Schätzwert aus dem Lager (genau ein angebrochener Rest → dieser, sonst eine volle Rolle). In Bambu Studio steht dann „geschätzt“ in der Notiz. Genau wird es, sobald du die Rolle wiegst oder einträgst.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.15.0 – 08.11.2026
- Füllstand auch in Bambu Studio: SchichtLohn trägt deine Rollen mit den aktuellen Gramm in den Filament Manager deines Bambu-Kontos ein. Studio und die Handy-App zeigen dann auch bei Fremdrollen, wie voll sie sind. Einschalten unter Einstellungen → SchichtLohn-Server → „Bambu Studio · Filament Manager“.
- Zur Wahl: „Rollen im AMS“ (nur was gerade im Drucker steckt) oder „Ganzes Lager“ (auch die Rollen im Regal, ohne Bambu-Lab-Sorten – die kommen über den Chip von selbst). „Aus“ entfernt die Einträge wieder.
- Nach jeder Abbuchung, jedem Wiegen und alle 30 Minuten wird nachgezogen – auch wenn Bambu einen Wert von sich aus verstellt hat. Rollen mit Bambu-Chip und eigene Einträge in Bambu Studio bleiben unberührt.
- Braucht die Anmeldung unter Bambu-Cloud. Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.14.1 – 08.11.2026
- Genauerer Absturz-Wächter: Lädt Safari die App neu, weil sie zu viel Speicher braucht, steht jetzt im Protokoll der SchichtLohn-App, was die App zu dem Zeitpunkt im Speicher hatte – mit einem Verlauf der letzten drei Stunden (alle 10 Minuten ein Messpunkt). Daran lässt sich erkennen, was mit der Zeit wächst.
- Die Absturzmeldung wurde bisher vom Server abgelehnt; jetzt kommt sie an.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.14.0 – 08.11.2026
- Gewicht live: Legst du eine Rolle auf die Waage, läuft die Zahl im Lager, unter „Heute“ und bei „Spule erkannt“ flüssig mit (bis zu 10 Werte pro Sekunde) statt in Sprüngen. Auch „Filament übrig“ und der Füllbalken gehen mit.
- Die schnellen Werte werden nur angezeigt, nicht gespeichert – im Lager bleibt es bei einem Wert pro Sekunde.
- Waage 1 (Sensorplatine) kann das schon; Waage 2 (SC01 Plus) braucht dafür die Display-Firmware 1.14.0.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.13.0 – 07.11.2026
- Leere Spule je Hersteller: unter Einstellungen → Lager steht, was die leere Spule eines Herstellers wiegt – voreingestellt Polymaker mit 140 g (Herstellerangabe für die 1-kg-Pappspule). Gilt für alle Sorten dieses Herstellers, auch neue: an der Waage, im Lager und bei „Spule erkannt“. Alle anderen bleiben bei 250 g.
- Bei jeder Sorte gibt es jetzt das Feld „Leere Spule“ (unter „Technische Daten“) für Ausnahmen, z. B. nach dem Wiegen einer leeren Spule. Ein eigener Wert geht immer vor.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.12.1 – 07.11.2026
- Waagen bekommen einen eigenen Anzeigenamen: unter Waage → Einstellen → „Anzeigename in SchichtLohn“ – groß, klein und mit Leerzeichen, z. B. „Filamentwaage ohne Display“. Die Waage startet dafür nicht neu; der Name im Netzwerk bleibt klein. Geht auch bei Waagen ohne eigene Web-Oberfläche.
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht.

## 3.12.0 – 07.11.2026
- NFC-Aufkleber über die Waage beschreiben: Im Fenster „Etikett“ einer Sorte „Über die Waage beschreiben“ tippen und die Rolle mit einem leeren NTAG213/215-Aufkleber auf die Waage legen. Die Waage schreibt den Link zur Rolle drauf und merkt sich den Chip bei der Sorte – danach öffnet das iPhone die Rolle, wenn man es an den Aufkleber hält, und die Waage erkennt sie.
- Braucht die neue Waagen-Firmware (Sensorplatine 2.26.0, SC01 Plus ohne Sensorplatine 1.13.0).
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.11.0 – 07.11.2026
- Waagen aktualisieren sich selbst: „Nach Update suchen“ an der Waage holt die neue Firmware über SchichtLohn von GitHub (`/api/waagen_update/…`). Die Waagen brauchen dafür kein HTTPS.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.10.2 – 07.11.2026
- Fast leere Rolle (30 g oder weniger): „Achtung: ±10 g möglich“ auf „Spule erkannt“, auf „Heute“ und bei den Waagen im Lager – Leerspulen wiegen je nach Papphülse ein paar Gramm mehr oder weniger.
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht.

## 3.10.1 – 07.11.2026
- Etikettendruck über SchichtLohn: Anfragen gehen jetzt direkt an Home Assistant statt über den Supervisor – die Druck-Integration hatte sie mit „nur im Heimnetz“ abgelehnt.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.10.0 – 07.11.2026
- Etikettendruck für Waagen, die an SchichtLohn melden: Der Server reicht die Aufrufe an deine Integration m20_druckbruecke in Home Assistant weiter. Waage 2 (SC01 Plus) zeigt damit M20 Pro und M110 und kann darauf drucken, statt „Integration m20_druckbruecke fehlt“ zu melden.
- Server-Änderung: Update der SchichtLohn-App in Home Assistant einspielen.

## 3.9.9 – 07.11.2026
- Lager, Waagen: Die erkannte Rolle („Per NFC erkannt“) steht jetzt direkt unter dem Gewicht. Temperatur und Speicher stehen nur noch klein ganz unten (orange, wenn es zu warm oder voll wird).
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht.

## 3.9.8 – 07.11.2026
- Stil „Türkis“, Lager: Zusätze wie „21 % von 1 kg“ oder „A1 mini“ stehen wieder hinter dem Wert statt darunter – die Kacheln bleiben flach. Nur wenn es nicht passt, rutscht der Zusatz in die nächste Zeile.
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht.

## 3.9.7 – 07.11.2026
- Stil „Türkis“: Im Lager sehen AMS-Feuchte und die Waagen jetzt aus wie „Bestand“ – jeder Wert als Kachel mit farbigem Streifen, auf dem Handy zwei nebeneinander.
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht, kein Update in Home Assistant nötig.

## 3.9.6 – 07.11.2026
- „Heute“ mit zwei Waagen: auf dem iPhone ein gemeinsamer Block „Waagen“ mit „Waage 1“ und „Waage 2“, auf Mac und iPad stehen die beiden Waagen nebeneinander.
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht, kein Update in Home Assistant nötig.

## 3.9.5 – 07.11.2026
- „Heute“: Jede Waage hat ihren eigenen Block („Waage 1“, „Waage 2“) – liegen auf beiden Rollen, siehst du beide.
- „Heute“ auf dem Handy: Der Text unter der Rolle („etwa … g Filament · … %“) bricht jetzt um, statt unter die Grammzahl zu laufen.
- Nur Oberfläche: in SchichtLohn → Einstellungen „Aktualisieren“ reicht, kein Update in Home Assistant nötig.

## 3.9.4 – 07.11.2026
- „Spule erkannt“: Jede Waage hat ihr eigenes Feld – liegen auf beiden Waagen Rollen, stehen zwei Felder nebeneinander (auf dem Handy untereinander). Jedes Feld lässt sich einzeln schließen. Rollen, die beim Öffnen schon aufliegen, werden auch gezeigt (ohne Ton).

## 3.9.3 – 07.11.2026
- Lager auf dem Handy: Nichts läuft mehr über den rechten Rand hinaus. Der Bestand zeigt Gesamt, Sorten, Rollen und Wert als vier gleich große Kacheln in zwei Reihen, die Werte der Waagen stehen ordentlich in zwei Spalten.

## 3.9.3 – 07.11.2026
- „Heute“: Die Waagen-Karte nennt jetzt die Waage, die gerade etwas zeigt („Waage 1“ oder „Waage 2“), statt nur „Waage“.

## 3.9.2 – 07.11.2026
- „Spule erkannt“: Hältst du eine Rolle mit NFC-Chip an eine Waage, erscheint auf „Heute“ und im Lager oben eine Karte mit Material, Farbe, Restgewicht und Tag-ID – mit kurzem Ton. Bekannte Rollen öffnest du mit „Zur Rolle“, neue Bambu-Spulen legst du mit „Neu anlegen“ gleich mit allen Werten an. Auf dem iPhone kommt der Ton, sobald du die App einmal angetippt hast.
- Zwei Waagen heißen jetzt „Waage 1“ und „Waage 2“ (statt „Filamentwaage-2“).

## 3.9.1 – 06.11.2026
- Neuer Stil „Türkis“ unter Einstellungen → Design: dunkel mit türkisem Akzent, Kennzahlen als Kacheln mit farbigem Streifen, Reiter als umrandete Pillen und kräftigere Füllbalken im Lager. Die Rollen sehen aus wie bisher. Hell und dunkel möglich.

## 3.9.0 – 06.11.2026
- Waage erkennt Rollen per NFC: Auf „Heute“ und in der Waage-Kachel im Lager steht jetzt, welche Rolle gerade aufliegt – mit Farbe, Herstellerlogo und Material. Bambu-Chips werden auch erkannt, wenn die Sorte noch nicht im Lager ist.
- Die Waage zeigt jetzt auch, wie viel Filament noch auf der Rolle ist (ohne Leerspule, mit Anteil an der vollen Rolle).
- „Heute“ und Einkaufsliste: Rollen sehen aus wie im Lager (in Farbe, mit Füllstand) und tragen das Herstellerlogo. Neue Symbole im SchichtLohn-Look für Trocknen, Feuchte und Warnungen.

## 3.8.9 – 06.11.2026
- Das Gewicht der Waage erscheint im Lager schneller (zusammen mit Waagen-Firmware 2.24.6 nach etwa 1–2 Sekunden).

## 3.8.8 – 06.11.2026
- „Waage einstellen“: Das Fenster lässt sich wieder mit dem X schließen und lädt nicht mehr bei jedem Klick neu (Eingaben blieben dadurch nicht stehen).

## 3.8.7 – 05.11.2026
- Waage aus SchichtLohn einstellen: In der Kachel jeder Waage gibt es jetzt „Einstellen“ – Tara, Kalibrieren, Nullpunkt-Nachführung, Leerspulen-Gewichte, NFC, Etiketten und Name. Klappt auch unterwegs und in der Home-Assistant-App, weil SchichtLohn die Einstellungen an die Waage weiterreicht.
- Daneben öffnet ein Link-Knopf die komplette Weboberfläche der Waage (im Heimnetz oder über Tailscale).

## 3.8.6 – 05.11.2026
- Gleiche Sorte in verschiedenen Rollengrößen (z. B. 1 kg und 2 kg): Rollen, die nicht 1 kg haben, tragen die Größe jetzt im Namen („… · 2 kg“).
- Abbuchen nach Fach: Passen mehrere Sorten zu einem AMS-Fach, bucht SchichtLohn bei der Sorte ab, deren Rolle in diesem Fach eingetragen ist. Im Fenster des Fachs wählst du dafür unter „Welche Rolle steckt drin?“ die richtige Sorte. „Ins Fach am Drucker schreiben“ merkt sich die Sorte ebenfalls für das Abbuchen.

## 3.8.5 – 05.11.2026
- Mehrere Waagen: Bekommt eine weitere Filamentwaage in ihren Einstellungen einen eigenen Namen (z. B. „waage2“), zeigt SchichtLohn sie als eigene Kachel im Lager. Beim Wiegen einer Rolle nimmt SchichtLohn das Gewicht der Waage, auf der zuletzt etwas gelegt wurde.

## 3.8.4 – 04.11.2026
- Telegram-Meldungen einstellbar: bei welchen Prozenten der Fortschritt gemeldet wird (z. B. 50 %, 25/50/75 %, alle 10 % oder eigene Stufen), eine Meldung kurz vor Druckende (5–30 Minuten vorher), welche Ereignisse überhaupt gemeldet werden (Start, Pause, fertig, abgebrochen, Fehler) und ob das Kamerabild mitkommt. Zu finden unter Einstellungen → Meldungen → Telegram.

## 3.8.3 – 04.11.2026
- Neu: Dateimanager. Unter Druckaufträge zeigt „Dateien“ alle Druckdateien, die SchichtLohn von den Druckern gesichert hat – mit Bild, Drucker, Datum, Druckzeit, Gramm und Farben. Suchen, nach Drucker filtern, sortieren, herunterladen oder löschen.
- Neu: Druckdateien wieder an einen Drucker schicken – nur hochladen oder direkt starten. Vor dem Start wählst du Platte und AMS-Fächer; SchichtLohn schlägt die passenden Fächer vor und lässt nur Drucker zu, für die die Datei geslict ist.
- Neu: Ein AMS-Fach antippen und unter „Im Drucker eintragen“ eine Sorte aus dem Lager wählen – der Drucker übernimmt Material, Farbe, Profil und Düsentemperatur wie bei „Fach bearbeiten“ in Bambu Studio.
- Neu: Notaus je Drucker (roter Knopf in „Drucker jetzt“): Druck stoppen (2× tippen) oder Strom aus über die zugeordnete Steckdose in Home Assistant (3× tippen).
- Eingeklappte AMS bleiben eingeklappt.

## 3.8.2 – 04.11.2026
- Abgebrochene Drucke zeigen jetzt neben der abgebuchten Menge auch, wie viel die ganze Druckdatei gebraucht hätte – z. B. „34 von 46 g“ auf der Kachel und unter „Zuletzt abgebucht“. Gilt auch, wenn Teile übersprungen wurden. Abgebucht wird weiter nur, was wirklich gedruckt wurde.

## 3.8.1 – 03.11.2026
- Neu: Installer für Synology und andere Server mit Docker. Ein Befehl richtet SchichtLohn ein, fragt nach Tailscale, Preisquellen (Shops, eBay, AliExpress – jede einzeln wählbar) und Zugangsschlüssel und kann die Daten vom bisherigen Server übernehmen.
- Beim Übernehmen kannst du wählen: alles inklusive Zugänge oder nur Lager, Drucke und Preise – dann bleiben eBay-, AliExpress- und Claude-Schlüssel beim alten Server.

## 3.8.0 – 03.11.2026
- Neu: Jede Rolle im AMS hat ihre eigene Grammzahl. Unter jeder Spule in „Drucker jetzt“ steht, wie viel auf genau dieser Rolle ist – auch wenn mehrere Rollen derselben Sorte im AMS stecken.
- Ein Tipp aufs Fach öffnet die Rolle: Gramm von der Waage übernehmen (Leerspule wird abgezogen), „Volle Rolle“ oder Gramm von Hand eintragen. Dort steht auch, was seit dem Eintragen von dieser Rolle abgebucht wurde, mit Druckdatei und Zeit.
- Nach dem Druck zieht SchichtLohn genau von der Rolle im benutzten Fach ab. Läuft sie leer und das AMS wechselt auf dieselbe Sorte in einem anderen Fach, wird der Rest dort abgebucht.
- Verbrauch: Unten stehen jetzt die einzelnen Drucke mit Dateiname, Zeit, Drucker, Fach und Sorte – abgebrochene und von Hand zugeordnete sind markiert.

## 3.7.1 – 03.11.2026
- Neu in den Einstellungen unter „SchichtLohn-Server“: die Karte „Zugang“. Dort erzeugst du einen Schlüssel für den Server, trägst einen eigenen ein oder schaltest ihn wieder aus – ohne Umweg über Home Assistant. Der Schlüssel bleibt bei Updates erhalten und wird nur auf Knopfdruck neu erzeugt.
- Neu: die Karte „Claude“ mit der Adresse zum Kopieren, mit der Claude direkt mit deinem Lager arbeitet.
- Beim Umzug von einem anderen Server behält der neue Server seinen eigenen Schlüssel.

## 3.7.0 – 03.11.2026
- Neu: Claude kann direkt mit SchichtLohn arbeiten. Über eine eigene Adresse fragt Claude dein Lager, die Drucker, das Druckprotokoll und den Verbrauch ab, legt Sorten an, ändert Druckwerte, Preise oder Bestand und bucht Verbrauch ab. Löschen geht nur in der App.
- Die Adresse enthält einen geheimen Schlüssel. Wer sie kennt, kann das Lager ändern – also nicht weitergeben.

## 3.6.2 – 02.11.2026
- Kamera: Das Live-Bild lädt jetzt zuverlässig. Bisher blieb es bei manchen Druckern (z. B. H2C) schwarz.
- Das Kamerabild ist am großen Bildschirm nicht mehr so riesig, auch im Vollbild passt es ins Fenster.

## 3.6.1 – 02.11.2026
- Neu: „Zuletzt abgebucht“ unter Druckaufträge. Dort siehst du nach jedem Druck, was von welcher Spule abgezogen wurde und wie viel noch da ist. Nicht zugeordnete Reste kannst du direkt zuordnen.
- Nach einer Abbuchung kommt in der App eine deutliche Meldung mit Spule, Gramm und Restbestand. Öffnest du die App später, siehst du, wie viele Abbuchungen seitdem dazugekommen sind.

## 3.6.0 – 02.11.2026
- Neu: Druckerkameras in „Druckaufträge“ → „Drucker jetzt“. Das Kamerasymbol neben einem Drucker öffnet das Live-Bild, ein Tipp aufs Bild zeigt es im Vollbild. Die Bilder kommen über Home Assistant, damit gehen sie auch unterwegs über Tailscale.
- Unten im Block stellst du ein, wie oft das Bild kommt: Live, jede Sekunde, alle 2 oder alle 5 Sekunden. Klappt der Live-Strom nicht, kommt automatisch jede Sekunde ein neues Bild.

## 3.5.0 – 02.11.2026
- Neu: Reiter „Preisvergleich“. Such nach Marke, Material oder Farbe (z. B. „PETG schwarz“) und sieh alle Shops nebeneinander – nach Preis je kg sortiert, die günstigste Spule markiert, Sorten aus deinem Lager gekennzeichnet.
- eBay und AliExpress werden dabei live mitgesucht (mit Versand, wenn der Händler ihn nennt, sonst mit deiner Pauschale).
- Startseite mit den günstigsten 1-kg-Spulen je Material und Marke. Filter für Material, Gewicht, Spule/Refill und Marke.

## 3.4.0 – 02.11.2026
- Neu: Der Server liest jetzt alle Druckdateien aus dem Speicher deiner Drucker (auch aus Unterordnern) und legt von jeder eine Kopie auf dem Server ab. Zeitraffer und Protokolldateien bleiben auf dem Drucker.
- Neu: Drucke ohne Gramm (z. B. aus Spooly) werden mit der passenden Druckdatei ergänzt – Gramm je Filament und Druckzeit laut Datei, bei abgebrochenen Drucken anteilig. Drucke ohne Bild bekommen das Vorschaubild aus der Datei.

## 3.3.3 – 02.11.2026
- Behoben: Die App (vor allem auf dem iPhone über Tailscale) zeichnete sich ständig komplett neu, wenn die Verbindung zum Server kurz abriss. Der Server meldet sich jetzt öfter, damit die Verbindung offen bleibt, und die App zeichnet nur noch neu, wenn sich wirklich etwas geändert hat.

## 3.3.2 – 02.11.2026
- Neu: „Spooly-Import entfernen“ unter Einstellungen → SchichtLohn-Server → Druckprotokoll nimmt alle aus Spooly übernommenen Drucke wieder heraus.
- Der Spooly-Import nimmt nur noch die Druckliste aus Spooly an und meldet bei einer falschen Datei, was darin war.

## 3.3.1 – 01.11.2026
- Behoben: Nach einem Neustart des Servers konnte die Druckerliste verschwinden, wenn mehrere Drucker gleichzeitig über die Cloud verbunden wurden – dabei gingen auch die IP-Adressen verloren.
- Behoben: Beim Übernehmen aus der Bambu-Cloud oder beim Bearbeiten eines Druckers konnte ein veralteter Stand die eingetragenen Drucker überschreiben – dabei gingen IP-Adressen verloren. Jetzt wird die Druckerliste vorher immer frisch geholt, IP und Zugangscode bleiben erhalten, und die Liste kann nicht mehr versehentlich ganz geleert werden.

## 3.3.0 – 01.11.2026
- Neu: Der Server schreibt jeden Druck mit, den er enden sieht – auch Drucke, die Bambu Studio direkt übers Heimnetz schickt und die deshalb nicht in der Bambu-Cloud stehen. Mit Name, Zeit, Gramm je Filament und Vorschaubild aus der Druckdatei. Du findest sie unter „Druckaufträge“.
- Neu: Alle 6 Stunden liest der Server die Druckdateien im Speicher deiner Drucker (bei Druckern mit IP-Adresse). So tauchen auch ältere Drucke auf, mit Gramm und Druckzeit laut Datei.
- Neu: Drucke aus Spooly übernehmen – unter Einstellungen → SchichtLohn-Server → Druckprotokoll die Datei aus Spooly auswählen.

## 3.2.48 – 01.11.2026
- Fächer und Sorten werden jetzt nach der Farbe zugeordnet, wie das Auge sie sieht: Grau bleibt Grau, egal ob hell oder dunkel, und wird nicht mehr mit einem hellen Grün verwechselt. Gilt für die Anzeige im Lager, die Meldung „Fach nicht zugeordnet“ und die Abbuchung nach dem Druck.

## 3.2.47 – 01.11.2026
- Fächer werden wieder erkannt: Beim ersten Start holt sich der Server einmal die Bambu-Profile und gelernten AMS-Farben, die du früher in Home Assistant den Sorten zugeordnet hast. Nur fehlende Angaben werden ergänzt – Bestand, Preise und alles andere bleiben, wie sie sind.

## 3.2.46 – 01.11.2026
- Neu: „Fach nicht zugeordnet“ kommt jetzt vom SchichtLohn-Server und prüft gegen dein SchichtLohn-Lager. Legst du ein Filament ins AMS (oder änderst Profil oder Farbe) und keine Sorte mit Bestand passt, bekommst du eine Handymeldung mit bis zu drei Vorschlägen.
- Ein Vorschlag in der Meldung öffnet SchichtLohn und ordnet das Fach gleich zu – „In SchichtLohn öffnen“ zeigt die Auswahl aller Sorten.
- Ist das Fach danach zugeordnet, verschwindet die Meldung vom Handy von selbst.

## 3.2.45 – 01.11.2026
- Lager: Die Auswahlmenüs (Material, Marke, Farbe, Ort, Sortierung) klappen nicht mehr von selbst zu, wenn Waage oder Drucker neue Werte melden – vor allem in Home Assistant hingen sie dadurch.

## 3.2.44 – 01.11.2026
- Einstellungen bleiben auf allen Geräten gleich: Speichert ein Gerät, das länger offen war (z. B. die Home-Assistant-App auf dem Mac), überschreibt es nicht mehr, was du inzwischen auf dem Handy eingestellt hast – es werden nur die Werte übernommen, die du auf diesem Gerät geändert hast.
- Kommt SchichtLohn aus dem Hintergrund zurück oder war kurz die Verbindung weg, holt es sich zuerst den aktuellen Stand von Einstellungen, Portfolio und Aufträgen.

## 3.2.43 – 01.11.2026
- Preise aus Shopseiten: Auch Sammelseiten (z. B. colorfabb.com „3D-Druck-Filamente“) werden jetzt deinen Sorten zugeordnet – Material und Farbe kommen aus dem Variantennamen („Varioshore TPU 95A Schwarz“).
- Preisliste: colorFabb Varioshore TPU von 3DJake ist dabei.
- Rechnungen: Leerzeichen in der Suche gehen wieder; alte Bambu-Rechnungen ohne Farbcode übertragen ihre Preise jetzt auch ins Lager.

## 3.2.42 – 01.11.2026
- Lagerpreise aus Amazon-Rechnungen: Bei Sorten mit Rechnungspreis steht jetzt „Gekauft bei Amazon · Händler · Datum“ mit Link zum Artikel – im Bearbeiten-Fenster unter „Preis je kg“ und in der Preisliste beim Lagerpreis. Auch Preise aus Bambu-Rechnungen zeigen, woher sie kommen.
- Änderst du den Preis von Hand, verschwindet der Hinweis automatisch.

## 3.2.41 – 01.11.2026
- Spulentypen heißen jetzt: Klar, Bambu Spule, FD3D, JAYO, Sunlu/JAYO, TINMORRY, FILAXIX und Polymaker.

## 3.2.40 – 01.11.2026
- Lager: Neuer Spulentyp „Schwarz mit Schlitzen“ – vier schmale Fenster mit je drei Kammern, an denen man den Füllstand sieht. Auswählbar unter Einstellungen → „Spule je Marke“.

## 3.2.39 – 01.11.2026
- Lager: Neuer Spulentyp „Klarsicht mit Rippen“ – durchsichtiger Flansch mit Rippengitter, glatter Fläche und großer klarer Nabe. Auswählbar unter Einstellungen → „Spule je Marke“.

## 3.2.38 – 01.11.2026
- Einstellungen: Neben jeder Marke zeigt ein kleines Bild, wie ihre Spule aussieht – es ändert sich sofort beim Umstellen.
- Kürzere Namen: „Milchig“ und „Lochmuster“.
- Auf dem Handy steht für die Einstellungen jetzt ein Zahnrad-Symbol in der Reiterleiste statt „Mehr“.

## 3.2.37 – 01.11.2026
- Lager: Neue Spulentypen – halbdurchsichtig (milchig), schwarz mit Lochmuster, Pappe schwarz-weiß und schlichte Pappe, dazu weiter Klarsicht und dunkel mit Fenstern.
- Unter Einstellungen → „Spule je Marke“ bekommt jede Marke aus dem Lager ihre eigene Spule; neue Marken bekommen den eingestellten Standard.
- Neu: „Spulen drehen sich“ – nur beim Drucken, immer langsam oder nie.
- Alles in allen drei Ansichten (stehend, frontal, flach liegend) und in der PDF-Bestandsliste.

## 3.2.36 – 01.11.2026
- Rechnungen: Bilder für Bambu-Lab-Bestellungen kommen jetzt aus dem Bambu-Store – bei Filament in der gekauften Farbe. Die Produktbilder sind außerdem größer und schärfer.

## 3.2.35 – 01.11.2026
- Rechnungen: Zu jeder Position gibt es jetzt ein kleines Produktbild. Der Server sucht es selbst – Amazon und AliExpress über die Artikelnummer, Bambu Lab im Bambu-Store (bei Filament in der gekauften Farbe) – und hebt es auf, damit die Karte schnell bleibt.
- Kein Bild gefunden oder ein falsches? Bild antippen und die Bildadresse aus dem Shop einfügen.

## 3.2.34 – 01.11.2026
- Lager: Die Spulen gibt es jetzt in drei Ansichten – stehend, frontal oder flach liegend. Auswahl unter Einstellungen → „Ansicht der Spulen“.
- Die Größe richtet sich nach dem Spulengewicht: 250- und 500-g-Rollen sind kleiner, 2, 3, 5 und 10 kg werden breiter und etwas größer.

## 3.2.33 – 01.11.2026
- PDF-Bestandsliste: Die neuen Spulen gibt es jetzt auch im PDF – mit Füllstand, Refill auf Kartonkern und der in den Einstellungen gewählten Spulenart. Mit „Filamentrolle (klassisch)“ bleibt das PDF wie bisher.

## 3.2.32 – 01.11.2026
- Lager: Neue Spulen. Die Wicklung zeigt, wie viel Filament auf der angebrochenen Rolle noch drauf ist – eine fast leere Rolle sieht man sofort.
- Bambu-Spulen mit Klarsicht-Flansch, andere Hersteller dunkel mit Fenstern, Refills als Wicklung auf Kartonkern. Unter Einstellungen → „Farbe der Sorten anzeigen als“ lässt sich das ändern (auch Pappspule); die alte Rolle und das Farbquadrat gibt es weiter.
- Die Rolle, mit der gerade gedruckt wird, dreht sich und der Faden läuft heraus.

## 3.2.31 – 01.11.2026
- Lagerwert springt nicht mehr: Für Rollen ohne eigenen Preis schreibt SchichtLohn den geschätzten Shop-Preis einmal am Tag fest. Vorher hing der Wert davon ab, welche Preise beim Öffnen schon geladen waren (eBay und AliExpress fehlten in der Lager-Ansicht oft).
- Der Schätzpreis ist jetzt der Median der Shop-Angebote statt des Durchschnitts – eine einzelne teure oder spottbillige Rolle verzieht ihn nicht mehr. Fällt ein Shop aus, bleibt der letzte Preis stehen.
- Eigene Lagerpreise haben weiter immer Vorrang.
- Home-Assistant-Karte: Reste eines alten Zusammenführens entfernt, die die Karte unbrauchbar machen konnten.

## 3.2.30 – 01.11.2026
- Preisliste: Selbst übernommene Shoppreise (z. B. 3dk.berlin, Bambu Lab Store) verschwinden nicht mehr, wenn der Server kurz weg war (etwa beim Update). SchichtLohn holt sie automatisch nach, sobald der Server wieder da ist.

## 3.2.29 – 01.11.2026
- Kopfzeile: Unter „SchichtLohn“ steht wieder ein Untertitel – „Lager · Preise · Drucke“.
- Bambu Lab und Creality oben eckig wie die Reiter.

## 3.2.28 – 01.11.2026
- Kopfzeile: „SchichtLohn“ größer, der Untertitel „Druckpreise kalkulieren“ ist weg.
- Der Server-Zustand steckt jetzt im Logo: grüner Punkt = erreichbar, gelb = speichert, rot = offline. Die eigene „Server“-Anzeige entfällt.
- Bambu Lab und Creality oben als ruhige Felder ohne Rahmen; auf dem Handy steht alles in einer Zeile.

## 3.2.27 – 01.11.2026
- Rechner: Die Schätzung aus ungeslicten 3MF-Dateien und STL ist deutlich genauer. Feine Oberflächen (z. B. Zapfen, Rinde, Muster) zählen nicht mehr als riesige Wandfläche, und bei 3MF werden Füllung und Wandlinien aus der Datei übernommen.

## 3.2.26 – 01.11.2026
- Rechner: Ungeslicte 3MF-Dateien werden jetzt in der richtigen Größe geschätzt. Wurde ein Modell in Bambu Studio vergrößert oder gedreht, rechnet SchichtLohn das mit ein – vorher kamen solche Teile viel zu leicht und zu schnell heraus.

## 3.2.25 – 31.10.2026
- Bestandsliste: „Nach Marke“ und die Suche gehen wieder über die ganze Breite, sind aber nur so hoch wie die Umschalter darüber.

## 3.2.24 – 31.10.2026
- Bestandsliste: Die Umschalter haben wieder ihre gewohnte Größe; nur „Nach Marke“ und die Suche sind kleiner und schmaler.

## 3.2.23 – 31.10.2026
- Bestandsliste: Umschalter, Auswahl, Suche und Spalten-Knöpfe oben sind deutlich kleiner – mehr Platz für die Liste.

## 3.2.22 – 31.10.2026
- Handy-Ansicht aufgeräumt: Die Kopfzeile bleibt beim Scrollen deckend, auch mit dem Design „Durchsichtig“ – die Liste scheint nicht mehr durch.
- Lager: Einkaufsliste, Preisliste, Bestandsliste und Rückblick als gleich breite Knöpfe; Sortierung, Filter und Auf-/Zuklappen in einer Zeile, Scannen bis Filament in einer Reihe.
- Bestandsliste: Auswahl und Suche kleiner und nebeneinander, die Vorschau ist im dunklen Design dunkel (gedruckt und als PDF bleibt sie weiß).

## 3.2.21 – 31.10.2026
- Cloud und Heimnetz gleichzeitig: Bei Druckern über die Bambu-Cloud kannst du zusätzlich die IP-Adresse eintragen. Der Drucker bleibt über die Cloud verbunden, der Server holt aber die Druckdatei übers Heimnetz – so werden übersprungene Teile und Abbrüche auch bei Cloud-Druckern genau abgebucht.
- „IP suchen“ findet den Drucker im Heimnetz von selbst (der Zugangscode kommt aus der Bambu-Cloud), „Verbindung prüfen“ zeigt, ob der Zugriff klappt.

## 3.2.20 – 31.10.2026
- Übersprungene Teile werden nicht mehr mit abgebucht: Lässt du am Drucker Teile weg, zieht SchichtLohn nur ab, was wirklich gedruckt wurde – ausgerechnet aus der Druckdatei, Schicht für Schicht. Das klappt bei Druckern im Heimnetz; über die Bambu-Cloud gibt es nur eine Schätzung oder einen Hinweis.
- Neu in Druckaufträge: „Verbrauch anpassen“. Einen Druck auswählen, echte Gramm eintragen (oder „Alles auf … %“), SchichtLohn bucht den Unterschied im Lager nach oder zurück.
- Ein Tipp auf das Vorschaubild zeigt es groß, mit Name, Drucker, Zeit und Gewicht.

## 3.2.19 – 31.10.2026
- Versand wird mitgerechnet: Nennt eBay den Versand nach Deutschland, steckt er im Preis („inkl. 4,90 € Versand“ oder „versandkostenfrei“). Fehlt die Angabe – bei AliExpress immer –, rechnet SchichtLohn deine Versandpauschale dazu.
- Die Pauschalen trägst du unter Einstellungen → Preisvergleich ein (eBay und AliExpress getrennt). Ohne Pauschale steht „zzgl. Versand“ dabei.

## 3.2.18 – 31.10.2026
- Neu: Abruf-Protokoll unter Einstellungen → Preisvergleich. Für jeden Preisabruf siehst du Zeit, Anlass (automatisch, von Hand, nach dem Speichern der Schlüssel), Dauer, Anzahl der Preise und Fehler.
- Ein Tipp auf einen Abruf zeigt für jede Sorte, was eBay und AliExpress geliefert haben: Preis, €/kg, ob per EAN oder Suche gefunden – oder warum nichts gefunden wurde.

## 3.2.17 – 31.10.2026
- eBay- und AliExpress-Preise stehen jetzt überall: als eigene Zeilen in der Preisliste (mit €/kg, günstigstes Angebot markiert), in der Einkaufsliste und bei der Filamentwahl im Rechner („AliExpress ab …“).
- Der Preis je kg stimmt auch bei Mehrfachpacks und 3-kg-Rollen: SchichtLohn liest Rollengewicht und Stückzahl aus dem Angebot.

## 3.2.16 – 30.10.2026
- Druckmeldungen über Telegram klappen jetzt auch ohne Anmeldung bei der Bambu-Cloud: SchichtLohn liest Start, Stand, Pause, Fehler und Ende dann aus Home Assistant.
- „Fertig ca.“ zeigt die richtige Uhrzeit, und die Telegram-Testmeldung kommt mit einem Bild aus der Druckerkamera.

## 3.2.15 – 30.10.2026
- Telegram meldet jetzt den ganzen Druck: Start mit Vorschaubild und Fertig-Uhrzeit, Stand bei 25, 50 und 75 % mit Foto aus der Druckerkamera, Pause und Druckerfehler.
- Die Meldung zum Druckende kommt mit einem Kamerafoto vom fertigen Druck.

## 3.2.14 – 30.10.2026
- Telegram: Leerzeichen oder Zeilenumbrüche im kopierten Token stören nicht mehr; der Token taucht nie in Fehlermeldungen auf.

## 3.2.13 – 30.10.2026
- Neu: Handy-Meldungen über Telegram – auch ohne Home Assistant. Bot bei @BotFather anlegen, Token unter Einstellungen → Server → Telegram eintragen, fertig.

## 3.2.12 – 30.10.2026
- Etiketten für den M20 Pro werden direkt in seiner Auflösung (300 dpi) gezeichnet statt hochgerechnet – Schrift und QR-Code deutlich schärfer.
- Lager startet nach Marke sortiert, Etiketten-Werte als ruhige Tabelle.

## 3.2.11 – 30.10.2026
- Standardwerte für Carbon- und Glasfaser-Filamente (z. B. ASA CF, PETG GF) kommen jetzt von den passenden CF-/GF-Profilen.

## 3.2.10 – 30.10.2026
- Druckwerte ergänzt: Fehlen bei einer Spule Düse, Bett, Flow, K-Wert oder max. Volumenstrom, kommen sie jetzt aus den Filamentprofilen von OrcaSlicer und Bambu Studio (passend zu Marke, Material, Matt/Seide/CF …). Eigene Werte bleiben unverändert.
- Gibt es kein Profil der Marke, steht der übliche Wert des Materials drin und ist als Standardwert gekennzeichnet. Der K-Wert wird nie geschätzt.

## 3.2.9 – 30.10.2026
- Zwei Etikettendrucker: Hat die Waage mehrere Phomemo-Drucker in Home Assistant (z. B. M20 Pro und M110), wählst du im Etikett-Fenster, auf welchem gedruckt wird. Die Wahl wird gemerkt.

## 3.2.8 – 30.10.2026
- Neue Herstellerlogos: Filaxix und iFilament – damit haben alle Marken im Lager ein Logo.

## 3.2.7 – 30.10.2026
- Neue Herstellerlogos: Sunlu, Eryone, QIDI und Nobufil.

## 3.2.6 – 29.10.2026
- Preisliste aufgeräumt: Shops stehen als Zeilen in der Sorten-Kachel (Name, Preis, €/kg), die günstigste ist grün hinterlegt und markiert.
- Kennzahlen als schmale Leiste statt großer Kacheln.

## 3.2.5 – 29.10.2026
- Preisliste neu gestaltet: Kennzahlen oben (Sorten, mit Preis, Shops, Ersparnis gegenüber 3DJake), Markenlogos statt Namen, kompakte Shop-Kästchen, günstigstes Angebot grün markiert.
- 3DJake wird jetzt täglich aufgefrischt (Preise, Normalpreise, EAN) und findet neue Farben bekannter Serien selbst.

## 3.2.4 – 29.10.2026
- Neue Herstellerlogos: Jayo, Polymaker, Princore, Material4Print, Spectrum, Siraya Tech, Geeetech – freigestellt, passen sich hell und dunkel an.

## 3.2.3 – 29.10.2026
- Neu: **Preisliste** im Lager. Für jede Sorte die Preise aus den Herstellershops (Tinmorry, Princore mit Fiberlogy/Polymaker/Extrudr, Sunlu EU-Lager, Polymaker, Material4Print, CR3D, Das Filament, Nobufil) und von 3DJake, mit €/kg.
- Die Shoppreise werden jeden Morgen automatisch geholt.
- Einkaufsliste zeigt die günstigsten Shops mit Link.
- Unter Einstellungen → Funktionen abschaltbar.

## 3.2.2 – 29.10.2026
- Fertige Stile, jeweils hell und dunkel: Bambu Lab, SolidCraft, Graphit, Nord, Ozean, Sand, Kontrast.
- Text auf farbigen Knöpfen passt sich der Akzentfarbe an (dunkel auf hellen Farben).

## 3.2.1 – 29.10.2026
- Neu: **Design frei einstellbar** (Einstellungen → Design): Vorlagen (Glas, Flach & eckig, Weich & rund, Schwebend, Durchsichtig), hell/dunkel/automatisch, Akzentfarbe, Ecken, Rahmen, Schatten, durchsichtige Kacheln, Seitenhintergrund, Abstände.
- Schrift passt sich bei eigener Hintergrundfarbe automatisch an.

## 3.2.0 – 29.10.2026
- Neu: **Preisvergleich mit eBay und AliExpress**. Zugangsdaten unter Einstellungen → Preisvergleich; der Server sucht täglich das günstigste Angebot je Sorte (eBay per EAN), Anzeige in der Einkaufsliste.
- Verständliche Meldung, wenn die Filamentwaage für den Etikettendruck nicht erreichbar ist.

## 3.1.9 – 29.10.2026
- Neu: **Reicht die Rolle?** – der Rechner zeigt, ob das Filament im Lager reicht, was übrig bleibt und welche Rolle als Ersatz passt.
- Neu: **Spulen-Etiketten** wie auf der Filamentwaage, mit QR-Code zur Rolle; Druck über die Waage oder als Bild teilen. Scanner und Link `?rolle=` öffnen die Rolle direkt.
- Neu: **Jahresrückblick** – Kilo, Kosten, Drucke, Lieblingsfarben, Fehldrucke eines Jahres.
- Neu: **Meldung „Druck fertig“** aufs Handy mit Vorschaubild, Dauer und Verbrauch.
- Alles einzeln abschaltbar unter Einstellungen → Funktionen.

## 3.1.8 – 29.10.2026
- Herstellerlogos auch ohne Home Assistant (z. B. über Tailscale), keine Favicons mehr.

## 3.1.7 – 29.10.2026
- Alles aktualisiert sich selbst – keine Aktualisieren-Knöpfe mehr.
- Größere Vorschaubilder bei den Druckaufträgen.

## 3.1.6 – 29.10.2026
- Einkaufsliste mit knappen und aufgebrauchten Sorten und Händler-Links, Monatsverbrauch in der Bestandskarte, Verbrauch pro Farbe.
- Meldung bei knapper Sorte, Trocknungs-Hinweis für feuchteempfindliches Filament im AMS.

## 3.1.5 – 28.10.2026
- Bambu-Anmeldung vom Server übernehmen: einmal anmelden, alle Geräte verbunden.

## 3.1.4 – 28.10.2026
- Einstellungen in Gruppen, Test-Meldung an die Handys.

## 3.1.3 – 28.10.2026
- Meldungen an alle ausgewählten Handys aus Home Assistant.
