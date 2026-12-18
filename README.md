# Hybridheizung für Home Assistant

Heizkörper (z. B. tado über HomeKit) als Grundlast, Infrarotpanel als Booster am Schreibtisch. Zeitplan, Geofencing und Präsenz laufen komplett in Home Assistant.

## Regelung

| Situation | Heizkörper | Infrarotpanel |
|---|---|---|
| Niemand zu Hause | Abwesend-Temperatur | aus |
| Zu Hause, Zeitplan aus | Eco-Temperatur | aus |
| Zu Hause, Zeitplan an | Solltemperatur (+ tado-Ausgleich) | aus |
| Am Schreibtisch, im Zeitplan | Solltemperatur (+ tado-Ausgleich) | an, bis Soll erreicht |
| Am Schreibtisch, außerhalb des Zeitplans* | Eco-Temperatur | an, bis Soll erreicht |
| …mit **Abend-Override** | Solltemperatur (+ tado-Ausgleich) | an, bis Soll erreicht |

\* nur wenn „Außerhalb des Zeitplans nur Infrarot“ aktiv ist (Standard), sonst wie im Zeitplan.

- **Einschaltverzögerung:** Präsenz am Schreibtisch muss erst einige Minuten anliegen (Standard 2 min), kurzes Reingehen löst nichts aus.
- **Nachlaufzeit:** Nach dem Aufstehen gilt der Schreibtisch noch eine Weile als belegt (Standard 5 min).
- **Abend-Override:** Schalter `switch.<name>_abend_override`. Am Schreibtisch heizt dann auch abends der Heizkörper mit. Er geht um Mitternacht automatisch aus.
- **tado-Ausgleich:** Misst das Thermostat am Heizkörper wärmer als dein Raumsensor, wird sein Soll um die Differenz angehoben (0,5-K-Schritte, max. 3 K). So bringt die Gasheizung den Raum wirklich auf Temperatur, statt zu früh aufzuhören.
- **Schutz:** Maximale Infrarot-Laufzeit am Stück. Danach bleibt das Panel gesperrt, bis du den Schreibtisch verlässt.
- **Schonend für tado:** Das Thermostat wird nur beschrieben, wenn sich das Soll ändert.

**Presets:** Automatik (Standard), Komfort (Zeitplan ignorieren), Eco, Abwesend. Mit *Aus* werden Thermostat und Panel ausgeschaltet.

**Attribute für Dashboards:** `betriebsart` (`away`, `eco`, `comfort`, `desk`, `desk_ir`, `off`), `heizkoerper_soll`, `tado_ausgleich_k`, `abend_override`, `infrarot_aktiv`, `infrarot_laufzeit_min`, `infrarot_gesperrt`, `schreibtisch_belegt`, `jemand_zuhause`, `zeitplan_aktiv`.

## Installation & Updates

### Variante A: direkt aus Gitea (mit `git pull`)

Einmalig im Terminal / SSH-Add-on von Home Assistant:

```bash
cd /config
git clone https://git.asmediacloud.de/USERNAME/ha-hybrid-heating.git repos/ha-hybrid-heating
ln -s /config/repos/ha-hybrid-heating/custom_components/hybrid_heating /config/custom_components/hybrid_heating
```

Liegt dort noch eine alte Kopie von `custom_components/hybrid_heating`, diese vorher löschen.

Update:

```bash
cd /config/repos/ha-hybrid-heating && git pull
```

Danach Home Assistant neu starten.

### Variante B: über den Marketplace (HACS)

Der Marketplace funktioniert nur mit öffentlichen GitHub-Repositories. Lege in Gitea einen **Push-Mirror** auf ein öffentliches GitHub-Repository an (Repository → Einstellungen → Mirror). Das GitHub-Repo fügst du in Home Assistant unter Marketplace → Benutzerdefinierte Repositories als *Integration* hinzu. Neue Versionen erscheinen dann als normales Update. Für saubere Versionen: in `manifest.json` die Version erhöhen und einen Release/Tag `vX.Y.Z` anlegen.

### Einrichten

1. Einstellungen → Geräte & Dienste → Integration hinzufügen → „Hybridheizung“.
2. Entitäten wählen: Thermostat, Infrarot-Steckdose, Präsenzmelder, Personen (Geofencing), Zeitplan-Helfer, Raumtemperatursensor (außerhalb des Infrarot-Strahlbereichs).
3. Alle Werte lassen sich später unter *Konfigurieren* ändern.

## tado lokal über HomeKit

Ohne Auto-Assist erlaubt tado nur 100 Cloud-Anfragen pro Tag. tado über das HomeKit-Device-Integration lokal einbinden und die Cloud-Integration entfernen oder ihr Polling abschalten. In der tado-App für den Raum „Manuelle Steuerung am Gerät“ auf „Bis du den Zeitplan fortsetzt“ stellen, sonst überschreibt der tado-Zeitplan die Vorgaben.

## Tests

```bash
pip install -r requirements_test.txt
pytest
```

## Changelog

- **0.2.3** – Neuer Schalter „Feierabend“: Heizkörper auf Eco und Infrarot aus, bis der Zeitplan das nächste Mal startet (ohne Zeitplan: bis Mitternacht). Übersteht Neustarts; neues Attribut `feierabend`.
- **0.2.2** – Aufheiz-Boost: Liegt der Raum mehr als 1 K unter dem Soll, bekommt das Thermostat 25 °C (Ventil ganz offen); Ausstieg bei Soll − 0,5 K. Abschaltbar in den Optionen; neues Attribut `aufheiz_boost`.
- **0.2.1** – Raumsensor-Ausfall: letzter Wert wird 30 min gehalten, danach Schätzung aus tado minus Ausgleich (kein Flattern mehr); tado-Ausgleich ändert sich höchstens alle 10 min; neues Attribut `temperatur_quelle`.
- **0.2.0** – Einschaltverzögerung Präsenz, „Außerhalb des Zeitplans nur Infrarot“, Abend-Override mit Mitternachts-Reset, automatischer tado-Ausgleich.
- **0.1.0** – Erste Version.
