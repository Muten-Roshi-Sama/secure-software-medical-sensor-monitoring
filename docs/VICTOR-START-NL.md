# Victor: smartphone en BLE afwerken in VS Code

## Wat is af?

Deze versie voegt jouw sensor en smartphone toe aan de ziekenhuiscode uit de
aangeleverde `main`. De keten werkt: sensor versleutelt, smartphone stuurt door,
ziekenhuis controleert en bewaart, sensor controleert het ontvangstbewijs.
De bestaande dokter-, patiënt- en onderzoeker-API blijven hun eigen functies doen.

Gebruik voor het overnemen van de code eerst `START-HIER-NL.md` en
`CODEX-OPDRACHT.md` bovenaan het geleverde pakket. Kopieer geen volledige andere
branch over je werkmap. De integratie is op 1 november 2026 vergeleken met de opgehaalde GitLab-branches. De gecontroleerde basisbestanden van main, flaskAPI en Attacker_Branch kwamen overeen. main (`a101e5e`) is normaal samengevoegd op `victor/smartphone-ble`. Je eerdere lokale requirements en relay zijn bewaard in `C:\Users\victor\Downloads\team9-local-backup-20261101`. De nieuwe relay behoudt de route en validatie en voegt TLS en authentieke ontvangstbewijzen toe.

## 1. Pakketten installeren

Open je projectmap `C:\Users\victor\Projects\9` in VS Code. Stop een eventueel
nog draaiende oude smartphone-server met Ctrl+C. Open een CMD-terminal.

```cmd
cd /d C:\Users\victor\Projects\9
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
```

Je gebruikt Python rechtstreeks uit `.venv`; activeren is niet nodig.
Kies eventueel via Ctrl+Shift+P > Python: Select Interpreter de interpreter
`C:\Users\victor\Projects\9\.venv\Scripts\python.exe`.

## 2. Controleer eerst de complete keten

```cmd
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m scripts.demo_security
```

Op Windows met Python 3.11.2 zijn daadwerkelijk **165 tests geslaagd** (19,35 s, ??n Starlette-waarschuwing) en **27/27 live controles geslaagd**, met exitcode 0. De eerste demo-uitvoeringen slaagden inhoudelijk maar faalden bij het opruimen. De tijdelijke SQLite-verbinding wordt nu expliciet gesloten en de demo stopt op Windows de volledige zelf gestarte procesboom, inclusief de venv-launcher en zijn serverkindproces.
De demonstratie maakt zelf een tijdelijke demo met nieuwe sleutels aan, start de
twee servers op vrije lokale poorten en sluit ze daarna weer af. Je hoeft hiervoor
geen andere terminal of echte BLE-hardware te openen. Deze controles gebruiken
een tijdelijke database en laten jouw gewone demo ongemoeid.

Er kan een waarschuwing verschijnen dat Starlette in de toekomst een andere
testclient aanbeveelt. In de geteste pakketversies slagen de tests daarmee.
Een fout of mislukte test moet je wel oplossen voordat je pusht.

## 3. Wil je de app zelf laten draaien?

Maak één keer je eigen demo aan:

```cmd
.\.venv\Scripts\python.exe -m scripts.setup_demo
```

De privégegevens komen buiten Git, onder:

```text
C:\Users\victor\.secsoft\team9
```

Deze map bevat sleutels, sensortellers, een database en willekeurige demo-wachtwoorden.
De setup weigert een bestaande map te vervangen. Verwijder of herstel geen oude
sensorstaat terwijl je dezelfde sleutel blijft gebruiken.

### Terminal 1: ziekenhuis

```cmd
.\.venv\Scripts\python.exe -m scripts.run hospital
```

Het ziekenhuis luistert op `https://127.0.0.1:8000`, met TLS 1.3.

### Terminal 2: smartphone

Open Terminal > New Terminal en voer vanuit dezelfde projectmap uit:

```cmd
.\.venv\Scripts\python.exe -m scripts.run smartphone
```

De smartphone luistert op `http://127.0.0.1:8001`. Open desgewenst
`http://127.0.0.1:8001/health` of `/docs` in je browser. Dit is de lokale
HTTP-simulatie van de BLE-verbinding. Het bericht zelf is al versleuteld.

### Terminal 3: stuur één nepmeting

```cmd
.\.venv\Scripts\python.exe -m src.sensor.main --sensor-id sensor-abc-123
```

Een succesmelding betekent dat de sensor het geauthenticeerde ontvangstbewijs
voor precies zijn bericht heeft gecontroleerd. Een kaal HTTP 200 is onvoldoende.
Elke nieuwe opdracht reserveert een nieuwe teller en maakt een nieuwe nepmeting.

De bestaande teamregistraties werken ook:

| Sensor | Patiënt in de demo | Soort |
| --- | --- | --- |
| `sensor-abc-123` | `patient_john` | Hartslag |
| `sensor-def-456` | `patient_john` | Bloeddruk |
| `sensor-ghi-789` | `patient_jane` | Hartslag |

`python -m src.ble.main` en `python -m src.sensor.simulate_ingest` zijn compatibele
ingangen naar dezelfde simulator. De echte implementatie staat in `src/sensor`.

## 4. Dokterclient en accounts

```cmd
.\.venv\Scripts\python.exe -m src.doctor.main
```

De gebruikersnamen zijn dezelfde als in de teamseed. De setup genereert nieuwe
wachtwoorden; er is geen openbaar standaardwachtwoord. Voor deze lokale demo staan
de accounts in `C:\Users\victor\.secsoft\team9\hospital\demo-accounts.json`.
Open dit bestand alleen lokaal. Plaats het niet in Git, screenshots of de chat.
Bij een echte uitrol worden accounts apart uitgegeven; cliënten krijgen dan geen
bestand met alle demo-accounts.

De clients vertrouwen uitsluitend het publieke CA-certificaat uit
`public/ca.crt`. Installeer de CA niet globaal en schakel certificaatcontrole niet
uit. De automatische demonstratie gebruikt dezelfde controle.

## 5. Wat bij een fout?

| Melding | Betekenis / actie |
| --- | --- |
| Poort is bezet | Stop de oude server in die terminal met Ctrl+C. |
| Demo bestaat al | De setup heeft bestaande sleutels beschermd. Gebruik de startcommando's. |
| Configuratie of database ontbreekt | Gebruik een volledig geprovisioneerde demo; de app maakt geen nieuwe replaystaat aan tijdens ontvangst. |
| HTTP 401 | Sensor onbekend of authenticiteitscontrole mislukt. |
| HTTP 409 | Bericht is al verwerkt of heeft een oudere teller. |
| HTTP 422 | Berichtvorm, sensortype of tijdstip is ongeldig. |
| HTTP 502 / 504 | De smartphone kan het ziekenhuis niet veilig bereiken of krijgt niet tijdig een geldig antwoord. |
| HTTP 503 | Configuratie/integriteitsprobleem of te veel gelijktijdige verzoeken. Los de oorzaak op; reset geen tellers om dit te omzeilen. |

## 6. Commit en push

Controleer in VS Code dat je op `victor/smartphone-ble` staat. Gebruik de meegeleverde
Codex-opdracht om de gecontroleerde gewijzigde bestanden te committen en je eigen
branch te pushen. Neem geen databases, sleutels, `.venv` of demogegevens op.
Laat de Merge Request ook de kleine noodzakelijke ziekenhuisaanpassingen tonen.

## Wat jij tijdens de presentatie moet kunnen uitleggen

1. Waarom de smartphone geen geheime sensorsleutel krijgt.
2. Waarom de sensor vóór encryptie zijn teller vastlegt.
3. Waarom AES-GCM ook de sensor-ID en teller authenticeert.
4. Waarom anti-replay op de ziekenhuisserver moet gebeuren en na een herstart blijft bestaan.
5. Waarom TLS-certificaatcontrole nodig blijft naast sensor-encryptie.
6. Waarom het ontvangstbewijs aan precies één bericht gekoppeld is.
7. Welke aanvallen in deze demo getest zijn en welke aannames nog gelden.

De technische uitleg en de resterende groepsverantwoordelijkheden staan in
`docs/SMARTPHONE-BLE.md`.
