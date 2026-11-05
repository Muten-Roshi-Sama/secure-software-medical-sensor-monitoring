# Gerichte codevereenvoudiging

Datum: 5 november 2026. Branch: `victor/smartphone-ble`.
Uitgangspunt: commit `765dbab`; werkmap schoon en gelijk aan de remote branch.
De architectuur blijft: **sensor → smartphone → ziekenhuis → database**.

## Twee gekozen vereenvoudigingen

1. **Sensorverbindingen automatisch sluiten.** In `initialize_sensor`,
   `sensor_info` en `_build_packet_with_key` vervangt `with closing(...)` de
   herhaalde combinatie van `connection = None`, `finally` en `close()`.
   De verbinding sluit bij succes én fouten. De transactie en de expliciete
   `commit()` blijven zichtbaar. `closing` komt uit de Python-standaardbibliotheek;
   er is geen eigen resourceklasse of nieuwe dependency nodig.
2. **De smartphone-route één duidelijke taak geven.** `receive_ble_data` controleert
   of de relay klaar is, reserveert capaciteit, roept `_forward_to_hospital` aan
   en geeft capaciteit altijd vrij in `finally`. De nieuwe gewone async-functie
   bevat het bestaande HTTP-verzoek, de antwoordcontroles en foutafhandeling.
   Alles blijft in dezelfde module. De route gaat van 33 naar 14 regels.

De analyse vond ook kleine startwrappers, protocolklassen, configuratiecontroles
en gedeelde HTTP-logica. Die zijn behouden: de wrappers bewaren bestaande
startcommando's, de klassen valideren het protocol en de HTTP-controles begrenzen
onbetrouwbare invoer. Een generieke HTTP-helper voor sensor en telefoon zou hun
verschillende limieten en fouten juist achter extra configuratie verbergen.
De lange beveiligingsdemo blijft in herkenbare scenario-volgorde staan.

## Bestanden en omvang

| Bestand | Wijziging |
| --- | --- |
| [src/sensor/device.py](../src/sensor/device.py) | Drie herhaalde opruimblokken vervangen; 209 → 199 regels. |
| [src/smartphone/main.py](../src/smartphone/main.py) | Doorsturen uit de geneste route gehaald; 159 → 165 regels, met één extra functie. |
| [tests/integration/test_relay.py](../tests/integration/test_relay.py) | Eén test met vier foutscenario's toegevoegd; alle bestaande tests behouden. |
| Dit document | Uitleg, beveiligingsgrenzen en resultaten voor groepsreview. |

Totaal: **vier gewijzigde/toegevoegde bestanden**, waarvan twee applicatiebestanden.
De applicatiecode is samen vier regels korter. Het belangrijkste voordeel is dat
opruimen en het afhandelen van één relayverzoek gemakkelijker te volgen zijn.
Er zijn geen applicatiemodules, klassen of dependencies toegevoegd.

## De belangrijkste functies uitleggen

| Functie | Wat een groepslid moet kunnen uitleggen |
| --- | --- |
| `initialize_sensor` | Maakt uitsluitend een nieuw privébestand en bewaart identiteit, type, sleutel en teller 0. Bestaande toestand wordt nooit overschreven. |
| `_open_state` / `_read_state` | Openen alleen bestaande toestand en controleren dat er precies één geldige sensorregistratie staat. |
| `sensor_info` | Leest identiteit, type en teller voor de CLI; geeft de geheime sleutel niet terug. |
| `_build_packet_with_key` | Reserveert en commit een nieuwe teller voordat encryptie begint. Een fout na commit mag een teller overslaan, maar nooit hergebruiken. |
| `build_packet` / `send_packet` | Bouwen een versleuteld pakket; de sender verstuurt het eenmaal en accepteert alleen het bijbehorende authentieke hospitalreceipt. |
| `create_app` | Stelt de vertrouwde HTTPS-client, levensduur, routes en capaciteitslimiet in. |
| `receive_ble_data` | Reserveert een vrije plaats, stuurt door en geeft de plaats ook bij fouten vrij. Bij overbelasting volgt direct 503. |
| `_forward_to_hospital` | Stuurt de envelope naar het ingestelde ziekenhuis, begrenst de duur, controleert status/receipt en vertaalt netwerkfouten naar vaste HTTP-fouten. |
| `_read_bounded_response` | Weigert compressie en te grote antwoorden voordat een receipt wordt geparseerd. |

De telefoon controleert de structuur en sensor/teller van de receipt. **De sensor
controleert de MAC**, omdat alleen sensor en ziekenhuis de benodigde sleutel
kennen. Het ziekenhuis maakt de receipt pas na de databasecommit.

## Beveiliging die behouden blijft

| Controle | Behouden gedrag en bewijs |
| --- | --- |
| AES-GCM, AAD en receipts | Protocolcode ongewijzigd. De bestaande tests weigeren gewijzigde ciphertext, tags, identiteit, nonce/teller en vervalste of verwisselde receipts. |
| Veilige sensorstaat | Exclusieve provisioning, `mode=rw`, `BEGIN IMMEDIATE`, `synchronous=FULL`, tellerlimiet en commit vóór encryptie blijven staan. Tests voor parallelle zenders, fout tijdens encryptie en beschadigde/ontbrekende toestand slagen. |
| Replay en opslag | Hospitalcode ongewijzigd. Dubbele berichten, gelijktijdige duplicaten en replay na echte herstart worden geweigerd; waarden blijven authentiek versleuteld opgeslagen. |
| HTTPS | Vertrouwde CA, certificaatcontrole en TLS 1.3 blijven staan; redirects en omgevingsproxies blijven uitgeschakeld. De live-demo weigert een onbekende CA en TLS 1.2. |
| Invoer en beschikbaarheid | Strikte modellen, body-/responslimieten, compressieweigering, time-outs en gelijktijdigheidslimiet blijven staan. Een fout houdt geen capaciteit bezet. |
| Login en rechten | JWT, bcrypt, rollen en patient-/doctor-toewijzingen blijven ongewijzigd; bestaande hospitaltests en geautoriseerde live-reads slagen. |

De verplaatste doorstuurcode is ook structureel met het origineel vergeleken:
de controles en exceptionhandlers zijn gelijk. De capaciteitsvrijgave blijft
expliciet in de route. De bestaande routes, functiesignaturen, berichtvelden,
configuratievariabelen en startcommando's zijn behouden.

Noodzakelijke complexiteit mag niet worden weggehaald om regels te besparen:

- SQLite-tellerreservering moet atomair en duurzaam zijn vóór encryptie.
  `closing` sluit alleen de verbinding; het vervangt de expliciete commit niet.
  Alleen `with sqlite3.connect(...)` gebruiken garandeert geen gesloten verbinding.
- Canonieke berichtrepresentatie, AAD en sleutelafleiding zijn nodig voor
  authenticiteit en scheiding van sleuteldoelen.
- Async-I/O, streaming, totale deadlines en capaciteitscontrole begrenzen ook
  trage of kwaadwillige peers. Alleen een gewone HTTP-call is niet gelijkwaardig.
- Validatie bij elke vertrouwensgrens blijft nodig, ook wanneer een vorig onderdeel
  hetzelfde bericht al heeft gecontroleerd.

De bestaande beperkingen uit [PROJECT-STATUS.md](PROJECT-STATUS.md), waaronder
ontbrekende auditlogging, volledige rollbackdetectie en echte procesisolatie,
zijn hiermee niet opgelost. De resultaten bewijzen de geteste scenario's binnen
de bestaande vertrouwensaannames.

## Opnieuw uitgevoerde controles

Windows, Python 3.11.2, bestaande `.venv`. Geen dependencies gewijzigd.

| Controle | Vóór vereenvoudiging | Na vereenvoudiging |
| --- | --- | --- |
| `.\.venv\Scripts\python.exe -m pytest tests -q` | **165 passed, 1 warning in 23.60s**, exit 0 | **169 passed, 1 warning in 25.75s**, exit 0 |
| `.\.venv\Scripts\python.exe -m scripts.demo_security` | **27/27**, exit 0 | **27/27**, exit 0 |
| `git diff --check` | Schoon uitgangspunt | Geslaagd |

De vier extra testgevallen bewijzen dat na een hospitalafwijzing, onbeschikbaar
ziekenhuis, ongeldig receipt of time-out een volgend verzoek weer kan slagen,
zelfs bij één beschikbare plaats. Deze testgevallen slaagden ook afzonderlijk
tegen de oorspronkelijke applicatiecode vóór de refactor. Er zijn geen bestaande
tests verwijderd of afgezwakt. De waarschuwing is de bestaande Starlette/HTTPX-
TestClient-deprecation. Beide live-demo's gebruiken tijdelijke eigen processen,
sleutels en databases en eindigden inclusief opruimen met exitcode 0.

## Teamreview en Git

De hospitalcode en de code van doctor/researcher/attacker zijn niet herwerkt.
Voor deze wijziging staan geen aanpassingen aan andere teamonderdelen ter
goedkeuring open. Eventuele latere samenvoeging van hospitalroutes of wijzigingen
aan modellen, JWT/RBAC en databasekoppelingen moeten eerst met de betrokken
groepsgenoot worden gereviewd; ze vallen buiten deze vereenvoudiging.

Een geverifieerde lokale veiligheidskopie staat onder
`.runtime/simplification-20261105/before-simplification.bundle` en blijft buiten
Git. Alleen de vier genoemde bestanden horen bij de commit op
`victor/smartphone-ble`. Sleutels, databases en runtimebestanden worden niet
meegenomen. `main` blijft ongemoeid; er wordt geen merge request aangemaakt.
