# CiC-historie overzetten naar OpenQuatt

<img src="assets/brand/openquatt-logo-horizontal-adaptive.svg" alt="OpenQuatt" width="420" />

Met deze losse tool zet je dagelijkse energiehistorie uit de Quatt-cloud over naar OpenQuatt. De tool draait op je eigen computer.

## Downloaden

Kies op de [releasepagina](https://github.com/OpenQuatt/cic-insights-exporter/releases) de download voor jouw computer.

| Download | Voor |
| --- | --- |
| `OpenQuatt-CiC-Insights-macOS-universal2.zip` | Apple Silicon en Intel |
| `OpenQuatt-CiC-Insights-Windows-amd64.exe` | Windows x64 |
| `OpenQuatt-CiC-Insights-Windows-arm64.exe` | Windows ARM64 |

## Desktopbundel starten

- **macOS** – dubbelklik op **OpenQuatt CiC Insights.app**. Als je een ZIP hebt, pak die eerst uit.
- **Windows** – dubbelklik op het gedownloade **OpenQuatt CiC Insights**-bestand met extensie `.exe`. De app pakt Python zelf tijdelijk uit en verwijdert de bestanden bij normaal afsluiten.

De bundels bevatten Python en openen de importer in je standaardbrowser. Laat het appvenster open zolang je werkt. Sla je JSON-bestand op voordat je de app afsluit.

## Starten vanuit de broncode

Gebruik Python 3.11 of nieuwer. Open een terminal in deze map en start de importer.

```sh
python3 importer.py
```

Gebruik op Windows eventueel `py importer.py`. Als Python meldt dat de tijdzonegegevens ontbreken, installeer die dan met `py -m pip install tzdata`.

Installeer bij gebruik vanuit de broncode `ifaddr` met `python -m pip install ifaddr` voor netwerkdetectie. In de desktopbundels zit dit al.

De importer opent in je browser. Met `--no-browser` toon je alleen het lokale adres in de terminal. Stop de importer met Ctrl+C.

## Historie ophalen

1. Laat de CiC online. Kies **Zoek CiC op netwerk** of vul zelf het IP-adres of de CiC-ID in. Start de koppeling en druk op de fysieke knop van je CiC zodra de importer daarom vraagt.
2. Kies de installatie en het datumbereik. De importer haalt dagtotalen per maand op en toont welke dagen ontbreken. Vandaag kan nog onvolledig zijn. Gebruik meerdere exports voor een periode langer dan 120 kalendermaanden.
3. Download het JSON-bestand. Open in de OpenQuatt-webapp **Historie importeren**, selecteer het bestand en controleer de import voordat je die start.

De export bevat dagtotalen voor elektriciteitsverbruik en warmteproductie, met ketelwarmte waar Quatt die levert. Dagen zonder volledig dagtotaal worden apart vermeld. Datums worden bepaald in de tijdzone `Europe/Amsterdam`.

## Verbinding en gegevens

De webinterface is alleen bereikbaar vanaf dezelfde computer. De zoekknop kijkt naar de lokale JSON-feed op het actieve IPv4-netwerksegment, maximaal binnen de eigen /24. Als de eerste ronde niets vindt, probeert de importer het nog één keer. Bij het koppelen maakt de tool een mobiel profiel met de naam **OpenQuatt Importer** aan bij Quatt. De sessietokens staan alleen in het geheugen en verdwijnen wanneer je de tool afsluit of **Nieuwe sessie** kiest. Het mobiele profiel kan bij Quatt gekoppeld blijven. Het JSON-bestand bevat alleen importgegevens en het opgevraagde datumbereik.

De koppeling gebruikt de onofficiële Quatt Mobile API en is gebaseerd op code uit [home-assistant-quatt](https://github.com/marcoboers/home-assistant-quatt). Het importformaat volgt de [OpenQuatt Insights-export](https://github.com/OpenQuatt/home-assistant-openquatt/blob/main/tools/quatt-insights-export/README.md).

## Testen

```sh
python3 -m unittest discover -s tests -v
```

De tests gebruiken een nagebootste CiC en Quatt-cloud.

## Desktopbundels bouwen

Installeer de verpakkingsafhankelijkheden in een aparte Python-omgeving.

```sh
python -m pip install -r packaging/requirements.txt
```

Start op macOS `sh packaging/build_macos.sh` vanuit die omgeving. Voor de standaardbuild is een universal2-Python met Tcl/Tk nodig. Zet `OPENQUATT_MACOS_ARCH=arm64` voor een build alleen voor Apple Silicon. De app en ZIP verschijnen in `dist/macos/`.

Gebruik voor Windows de officiële [embeddable Python](https://www.python.org/downloads/windows/) en Zig op de bouwmachine. Start `python packaging/build_windows.py /pad/naar/python-3.14.6-embed-amd64.zip`. Voor ARM64 gebruik je het overeenkomstige ARM64-archief. Het uitvoerbestand verschijnt in `dist/windows/`.

Zie [RELEASING.md](RELEASING.md) voor het uitbrengen van een release.

## Licentie

Het project gebruikt [GPL-3.0](LICENSE). De desktopbundels bevatten de projectlicentie en deze README met de MIT-vermelding.

### MIT-vermelding van home-assistant-quatt

```text
MIT License

Copyright (c) 2019 - 2023  Marco Boers @marcoboers

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
