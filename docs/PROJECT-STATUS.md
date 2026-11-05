# Projectstatus — Developing Secure Software Systems

Controle uitgevoerd op **5 november 2026**, Windows, Python **3.11.2**, vanuit
`C:\Users\victor\Projects\9`, uitsluitend op `victor/smartphone-ble`.
Geteste broncode: `ef23b1c5e87146f1597ca75c34d567c68f6ece5a`. De bijbehorende
statuscommit wijzigt alleen documentatie; applicatiecode en tests blijven gelijk.

**Conclusie:** de geïmplementeerde keten Sensor → gesimuleerde BLE → smartphone →
hospital → database werkt, inclusief de bestaande gebruikers-API's. De branch is
technisch geschikt voor groepsreview en een latere integratiemerge. De volledige
groepsopdracht is **nog niet klaar voor definitieve oplevering**, vooral door het
ontbreken van auditlogging, login-/sleutelbeheermaatregelen en volledige
database-integriteitsbescherming. Er is niets naar `main` gemerged.

## 1. GitLab en werkelijk uitgevoerde integratie

`origin` is `git@gitlab.kuleuven.be:groep-t/courses/secsoft/2627/9.git`.
De werkmap was aanvankelijk schoon. `git fetch origin` is geslaagd; de fetchspec
omvat alle branches. `git ls-remote --heads origin` bevestigde deze vier branches:

| Remote branch | Commit vóór deze statuscommit | Unieke commits buiten Victor / main | Bevinding |
| --- | --- | --- | --- |
| `origin/main` | `a101e5e` | 0 / n.v.t. | Volledig voorouder van Victor; Victor liep twee commits voor. |
| `origin/victor/smartphone-ble` | `ef23b1c` | 0 / 2 | Identiek aan de lokale branch bij aanvang. |
| `origin/flaskAPI` | `75933c3` | 0 / 0 | Twee commits achter main; vier achter Victor. Hospitalwerk is al geïntegreerd. |
| `origin/Attacker_Branch` | `75933c3` | 0 / 0 | Dezelfde tip als flaskAPI; geen afzonderlijke attacker-implementatie. |

Er zijn **geen nieuwe remote commits** gevonden ten opzichte van de reeds
opgehaalde refs. De lokale branch `victor/secure-monitoring-prototype` op `2a09f19`
bevat evenmin unieke commits buiten Victor. De lokale `main` op `eca7361` is niet
bijgewerkt; de vergelijking gebruikte bewust `origin/main`.

Relevant groepswerk dat al in de geschiedenis zit:

| Commits | Reeds geïntegreerde functionaliteit |
| --- | --- |
| `482d491`, `046a23c`, `a14dd42` | FastAPI-hospital, SQLModel/SQLite, ontwikkelroutes en databasetests. |
| `63ad388`, `51789f6` | Bcrypt-login, JWT access/refresh, rollen en authenticatietests. |
| `5d2ac4b`, `555be40`, `cbfd8ba` | Doctorautorisatie, patient/researcher-routes en tests, interactieve doctorclient. |
| `6db452d`, merge `a101e5e` | DFD- en STRIDE-diagrammen; de voormalige docs-branch staat niet meer tussen de remote heads. |
| `5070814` | Victor: sensor/BLE/relay, beveiligde ingest/opslag, replay, TLS, receipts, provisioning en integratietests. |
| `ef23b1c` | Victor: systeem- en beveiligingsuitleg. |

Veiligheidskopie gemaakt en met `git bundle verify` gecontroleerd:
`.runtime/integration-20261105/before-integration.bundle`. Deze bevat de volledige
geschiedenis van Victor tot `ef23b1c` en wordt door `.gitignore` uitgesloten.
Er was geen ongecommit werk waarvoor een stash nodig was.

In deze volgorde uitgevoerd:

```powershell
git merge --ff-only origin/victor/smartphone-ble
git merge --no-edit origin/main
```

Beide meldden **Already up to date**. Er zijn dus geen nieuwe broncodecommits
samengevoegd en geen conflicten opgelost of teamwijzigingen overschreven.
Andere teambranches zijn niet gemerged. Er zijn momenteel **geen branches met
uniek werk waarvoor een afzonderlijke merge nodig is**. Ongepushte lokale
wijzigingen van groepsgenoten zijn hiermee niet zichtbaar; vraag hun vóór de
eindintegratie om hun werk te pushen en de bedoelde branch te bevestigen.

## 2. Werkelijk opnieuw uitgevoerde verificatie

De bestaande `.venv` is behouden. Alle **36 toepasselijke versies** uit
`requirements-lock.txt` komen overeen met de geïnstalleerde versies.
`python -m pip check` meldde `No broken requirements found`.
Installeren of opnieuw installeren was daarom niet nodig.

| Opdracht | Resultaat op 5 november |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest tests -q` | **165 passed, 1 warning in 25.91s**, exitcode 0; geen failures/skips. |
| `.\.venv\Scripts\python.exe -m scripts.demo_security`, eerste poging in sandbox | 25 controles geslaagd, daarna fout bij stoppen/herstarten en opruimen van tijdelijke Windows-processen; exitcode 1. Geen geslaagde volledige demo. |
| Dezelfde demo buiten de sandbox | **27/27 live checks passed**, exitcode 0, inclusief echte hospitalherstart en opruimen. |
| `git diff --check` | Geslaagd. |

De pytest-waarschuwing betreft Starlette's afbouw van de huidige HTTPX-TestClient-
integratie. Er is geen dependencywijziging gedaan om alleen deze waarschuwing te
onderdrukken. De eerdere 165 tests en 27 live-controles van 1 november zijn slechts
het vergelijkingspunt; bovenstaande aantallen zijn opnieuw behaald.

De twee achtergebleven services van de mislukte sandbox-poging zijn apart gestopt
na controle van PID, commando, poort en starttijd. Alleen de exacte tijdelijke
demomap is daarna verwijderd. De geslaagde herhaling vereiste geen codefix.
Tests en demo gebruiken nieuwe tijdelijke databases, sleutels en accounts.

| Testgroep | Geslaagde gevallen |
| --- | ---: |
| Bestaande hospital-, auth- en rollentests | 19 |
| Sensor, protocol en ontvangstbewijzen | 75 |
| Smartphone, HTTP-limieten en foutafhandeling | 44 |
| Ingest, opslag en replayintegratie | 27 |
| **Totaal pytest** | **165** |

### Aangetoonde beveiliging en grenzen van het bewijs

| Onderdeel | Bewijs uit deze uitvoering | Grens |
| --- | --- | --- |
| AES-256-GCM en authenticiteit | [Sensortests](../tests/integration/test_sensor.py), [ingesttests](../tests/integration/test_ingest.py), demo 5 en 9–14: gewijzigde ciphertext/tag, ID, teller/nonce en verkeerde sleutel geweigerd. | Vertrouwde sensor- en hospitalhosts; geen bescherming na diefstal van hun sleutel. |
| Replay en noncegebruik | Persistente teller, parallelle tellerreserveringen, fout vóór encryptie, gelijktijdige duplicaten, oude berichten; demo 8, 14–15 en 26. | Geen detectie van volledige rollback van vertrouwde sensor- of ziekenhuisopslag. |
| HTTPS en certificaatcontrole | Demo 1, 3–4: echte TLS 1.3, onbekende CA en TLS 1.2 geweigerd; [relaytests](../tests/integration/test_relay.py) voor onveilige configuratie/ontbrekende CA. | BLE is HTTP op loopback; geen echte radio-, pairing- of mobiele tests. TLS is gekoppeld aan de gedocumenteerde launcher. |
| Ontvangstbevestigingen | Exact pakket gebonden aan HMAC/HKDF-receipt na commit; vervalste/verwisselde receipts geweigerd; demo 6–7 en 27. | Gedeelde-sleutelauthenticatie, geen publiek bewijs; verloren receipt heeft geen herstelprotocol. |
| Login en JWT | [Authtests](../tests/hospital/routes/test_auth.py): juiste/foute login, refreshflow, access-token als refresh geweigerd, vervalste/missende token geweigerd. | Expiry/claims staan in de implementatie, maar hebben geen afzonderlijke negatieve tests in deze suite; geen MFA, revocation of refreshrotatie. |
| Doctorrechten | [Doctortests](../tests/hospital/routes/test_doctor.py), demo 20–22: token vereist, toegewezen patiënt toegestaan, niet-toegewezen patiënt geweigerd. | Toewijzings- en roltabellen worden zelf nog als vertrouwd aangenomen. |
| Patientrechten | [Patienttests](../tests/hospital/routes/test_patient.py) en integratietest met twee patiënten; demo 23 leest eigen ingested data. | Losse patientclient/portal ontbreekt; geen volledige rol×route-testmatrix. |
| Researcherrechten | [Researchertests](../tests/hospital/routes/test_researcher.py), integratietest en demo 24: rolafscheiding, alleen type/waarde/tijd in researchdata. | Directe ID's weglaten en tijd afronden bewijst geen anonimiteit. |
| Databaseopslag | Ingesttests: ruwe/researchrij en teller atomair, terugdraaien bij opslagfout, wijziging/verplaatsing van versleutelde waarden geweigerd; demo 25 en toegestane API-reads. | Waardeversleuteling beschermt niet alle metadata, verwijdering, rollen, toewijzingen of hele-DB-rollback. |
| Begrensde invoer/netwerk | Relay-/sensortests: grootte, framing, redirects, compressie, time-outs en gelijktijdigheid; demo 16–18. | Geen algemene brute-force-/DoS-verdediging of belastingstest. |
| Destructieve ontwikkelroutes | Ingesttest controleert seed/delete/reset; demo 19 controleert resetblokkade. | Alleen expliciet ingeschakelde vertrouwde ontwikkelmodus mag ze gebruiken. |
| Auditlogging | Geen auditimplementatie of audittests aangetroffen. | **Niet gerealiseerd**; gewone serverdiagnostiek is geen auditbewijs. |
| Standalone attacker en Docker | `src/attacker/main.py` is leeg; geen Dockerfile/Compose-configuratie in Git. | Geen standalone attacker- of containertest uitgevoerd; negatieve scenario's zitten wel in pytest/demo. |

## 3. Samenwerking van API, modellen, sleutels en rollen

De bestaande contracten zijn behouden en opnieuw gecontroleerd in broncode en
tests. De volgende routes vormen samen één systeem:

| Route | Authenticatie en koppeling |
| --- | --- |
| `POST /receive_ble_data` | Smartphone stuurt alleen de envelope door; houdt geen sensorsleutels. |
| `POST /ingest` | Hospital controleert sensorsleutel, geregistreerd type, tijd en replay; antwoord 201 met receipt na commit. |
| `POST /api/auth/login`, `POST /api/auth/refresh` | Bcrypt en apart JWT-secret; toegangstoken 15 minuten, refreshtoken 7 dagen. |
| `GET /api/doctor/patients` | Actuele databaserol doctor en alleen toegewezen patiënten. |
| `GET /api/doctor/patient/{patient_id}/measurements` | Doctor plus expliciete toewijzing; decryptie na autorisatie. |
| `GET /api/patient/me/measurements` | Patientidentiteit uit gevalideerde token en database; geen door cliënt gekozen patient-ID. |
| `GET /api/researcher/anonymized-data` | Alleen researcher; afzonderlijke researchtabel, zonder directe sensor-/patient-ID in de response. |

`User`, `Sensor`, `DoctorPatientLink`, `Measurement` en `AnonymMeasurement` zijn
behouden; `SensorReplayState` voegt de teller en sleutelfingerprint toe.
De sensorregistraties `sensor-abc-123` en `sensor-def-456` horen bij John;
`sensor-ghi-789` hoort bij Jane. Smith heeft John en Jane, House alleen John.
Deze koppelingen worden op de server bepaald en in tests gecontroleerd.

Elke sensor heeft een eigen willekeurige AES-sleutel. Hospitalwaardeversleuteling
gebruikt een afzonderlijke AES-sleutel, JWT een afzonderlijk geheim en receipts
een via HKDF afgeleide sleutel. De telefoon vertrouwt alleen het publieke
CA-certificaat. Provisioning vervangt bestaande sleutels/tellers niet; ontbrekende
of ongeldige configuratie wordt geweigerd. De uitvoering heeft geen bestaande
sleutels, accounts, tellers of gebruikersdatabase opnieuw geprovisioneerd.

## 4. Toetsing aan opdracht en threat model

Bronnen: [README](../README.md), [DFD](DFD.mmd), [DFD/STRIDE](DFD_STRIDE.mmd),
[protocol en vertrouwensgrenzen](SMARTPHONE-BLE.md),
[systeemuitleg](SYSTEM-EXPLANATION.md), broncode en tests. Een volledige originele
opdrachttekst/rubric en uitgewerkte tabel met alle SR-definities staan niet in deze
repository. Onderstaande SR-codes zijn overgenomen uit de README; dit is geen
bewijs dat alle formele opleveringscriteria zijn afgedekt. Het team moet de matrix
nog naast de originele opdracht leggen.

| Vereiste in huidige documentatie | Status en ontbrekend werk |
| --- | --- |
| Vertrouwelijkheid/integriteit van sensordata en transport | Werkend en getest binnen de expliciete PoC-vertrouwensgrenzen hierboven. |
| SR-B1 — sleutelbescherming | Privébestanden buiten Git en gescheiden sleuteldoelen werken. Rotatie, intrekken, herstel, veilige backup en echte proces-/OS-isolatie ontbreken. POSIX-bestandsmodi bewijzen geen Windows-ACL-isolatie. |
| SR-C1 — authenticatie | Bcrypt en JWT-signatuur werken. Geen MFA, loginthrottling of uitgeschreven beleid voor accountlevenscyclus. |
| SR-C2 — tokens/sessies | Access-/refreshflow werkt. Negatieve claim-/expirytests, revocation, refreshrotatie en reuse-detectie ontbreken. |
| SR-C3/C4 — toegangscontrole/privilege-escalatie | Rollen en doctor-patientkoppeling werken via API. Rechtstreekse wijziging van rollen, sensoreigenaar of toewijzingen in SQLite wordt niet cryptografisch gedetecteerd. |
| SR-C5 — researchprivacy | Directe ID's weggelaten en datum afgerond; individuele waarden blijven zichtbaar. Heridentificatierisico en passende aggregatie/minimalisatie moeten worden onderbouwd. |
| SR-D1 — audit van lezen en schrijven | Ontbreekt. Log succesvolle/geweigerde reads, ingestwrites, authenticatie en beheerhandelingen met actor, actie, object, resultaat en tijd; geen tokens, sleutels of medische plaintext in logs. |
| SR-D2 — manipulatiebestendigheid van logs | Ontbreekt. Ontwerp append-only logging met onafhankelijke vertrouwde verankering; test wijziging, weglaten, herordening, truncatie en rollback. Een hashketen alleen kan volledig herschreven worden als een aanvaller alles beheerst. |
| SR-E1 — beschikbaarheid | Lokale limieten werken. Account-/IP-throttling, begrensde queryresultaten, loguitvalbeleid en onderbouwde belasting-/DoS-tests ontbreken. |

De bredere DFD/STRIDE-diagrammen tekenen Secure Logging en portalverbindingen met
de database. Dit zijn ontwerpplannen: de huidige clients lezen via hospital-API's,
en Secure Logging bestaat nog niet in code. Koppel elke relevante STRIDE-dreiging
aan een concrete maatregel, test of expliciet geaccepteerd restrisico.
README-labels zoals “Unreasonable requirements” zijn geen aantoonbare vrijstelling
van formele opdrachteisen; laat afwijkingen inhoudelijk bevestigen.

## 5. Nog lopend teamwerk en planning tot 30 november

Op de onderzochte remote branches is geen afzonderlijke audit-, Docker- of nieuwe
attackerimplementatie zichtbaar. `flaskAPI` bevat het reeds geïntegreerde hospital;
de naam `Attacker_Branch` toont geen voortgang aan zolang de code leeg is.
`src/researcher/main.py` is eveneens leeg, hoewel de researcher-API werkt.
Eigenaars en eventuele nog ongepushte branches moeten door het team worden
bevestigd. Onderstaande planning is een voorstel, geen reeds gemaakte teamafspraak.

| Streefdatum | Taak | Controle voor afronding |
| --- | --- | --- |
| 8 november | Originele opdracht/rubric erbij nemen; SR-/STRIDE-matrix, eigenaars en branchafspraken vastleggen. | Elk verplicht criterium heeft eigenaar, testplan en acceptatiecriterium. |
| 15 november | Audit van reads/writes en geweigerde acties implementeren, met onafhankelijke integriteitsverankering en loguitvalbeleid. | Succesvolle en geweigerde reads/writes aantoonbaar; manipulatie, truncatie en rollback worden gedetecteerd. |
| 18 november | Integriteit van rollen, sensortoewijzingen, doctorlinks en replay-/DB-status beschermen; sleutelrotatie en herstelprocedure afwerken. | Negatieve tests voor rol-/eigenaarswijziging en rollback; herstel hergebruikt nooit een nonce onder dezelfde sleutel. |
| 21 november | Loginbeperking, tokenbeleid, volledige rol×route-matrix en researchprivacy onderbouwen/aanvullen. | Expired/malformed/wrong-type tokens geweigerd, scheiding tussen patiënten en rollen getest, privacyclaims begrensd. |
| 23 november | Afgesproken Docker/deployment en benodigde clients/attacker-demo afronden. | Services starten samen met geverifieerde TLS, geïsoleerde secrets en persistente replaystatus; aanvallen draaien uitsluitend op tijdelijke data. |
| 26 november | Bedoelde groepsbranches opnieuw ophalen, inhoudelijk reviewen en integreren volgens teamafspraak. | Volledige pytest- en live-demo opnieuw geslaagd op de daadwerkelijke integratiecommit; nieuwe functies hebben eigen negatieve tests. |
| 28 november | Eindrapport, diagrammen, demonstratie en Q&A oefenen. | Elk groepslid kan maatregelen, bewijs, aannames en restrisico's uitleggen. |
| 30 november, vóór 23:59 CET | Definitieve groepsreview, afgesproken merge en indiening. | Verplichte eisen afgedekt of formeel toegestane afwijkingen vastgelegd; actuele resultaten en schone Git-status. |

## 6. Git-hygiëne en besluit over de eindmerge

Deze controleronde verandert alleen documentatie. Geen nieuwe sleutels,
wachtwoorden, tokens, databases, logs of runtimebestanden horen bij de commit.
De lokale bundle blijft genegeerd. Er is geen force-push, history-rewrite,
`git reset --hard`, `git clean` of automatisch merge request gebruikt.

**Bestaand aandachtspunt:** `src/hospital/hospital.db` staat historisch al in Git.
De blob is identiek in `origin/main`, Victor en de werkmap
(`dfc28b95e56c32d70ea32895f055feb7e4e765ce`); het bestand is niet gebruikt of gewijzigd.
`.gitignore` haalt bestaande bestanden niet uit Git. Bespreek met het team het
uit tracking halen en controleren van deze historische demo-inhoud; er is hier
geen gedeelde geschiedenis herschreven. `data/seed.json` en testfixtures bevatten
bestaande demonstratiewachtwoorden; de normale setup vervangt die door nieuwe
willekeurige privéwachtwoorden vóór het starten van de demo.

**Technisch integreerbaar: ja, voor de huidige PoC en na groepsreview. Definitief
opdrachtklaar: nee.** Werk eerst de verplichte openstaande punten af en herhaal
de verificatie na elke latere teamintegratie. Push van deze controleronde is alleen
bedoeld voor `victor/smartphone-ble`; `origin/main` blijft ongemoeid.
