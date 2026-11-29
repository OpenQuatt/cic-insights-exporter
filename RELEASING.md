# Desktoprelease uitbrengen

Gebruik `v0.1.0-beta.1` als tag voor de eerste bèta. De OpenQuatt-handleiding en het importvenster verwijzen naar deze repo. Publiceer de downloads via GitHub Releases.

1. Laat de workflow **Desktop-app testen en bouwen** eerst handmatig lopen om een wijziging te testen. Maak daarna de releasetag. Een push van een tag die begint met `v` bouwt de versie opnieuw vanaf die tag.
2. Wacht tot de Python-tests, de macOS-build en de starttests op Windows x64 en ARM64 slagen. Download het workflow-artifact **desktop-downloads**. Dit bevat een macOS-ZIP, twee losse Windows-exe’s en `SHA256SUMS`. De workflow publiceert zelf geen release.
3. Test zonder ontwikkelomgeving op macOS en Windows het openen, CiC koppelen, JSON downloaden en importeren in OpenQuatt. Controleer op een schone machine welke meldingen de downloads bij het openen geven. De huidige macOS-build is ad-hoc ondertekend en de Windows-builds zijn ongetekend.
4. Maak een concept-prerelease voor de geteste tag. Gebruik de [bètatekst](packaging/release-notes-v0.1.0-beta.1.md) en voeg de drie downloads en `SHA256SUMS` als afzonderlijke bestanden toe. Voeg eventuele ondertekening en notarization toe vóór je de definitieve checksums maakt.
5. Publiceer de prerelease en controleer of alle drie de bestanden via de releasepagina te downloaden zijn.

Laat de bestandsnamen bij volgende releases gelijk. Verwijs vanuit de README naar de releasepagina.
