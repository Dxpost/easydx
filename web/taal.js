// EasyDX – taalkeuze (NL / EN)
// Het paneel is in het Nederlands geschreven. Staat de taal op Engels, dan wordt elke tekst die op
// het scherm komt (textContent, innerHTML, title, aria-label, placeholder) vertaald met het woordenboek
// hieronder. Lezen geeft de oorspronkelijke (Nederlandse) tekst terug, zodat de rest van de code
// gewoon blijft werken. Ontbreekt een vertaling, dan blijft de Nederlandse tekst staan.
(function () {
  'use strict';
  let taal = 'nl';
  try { taal = localStorage.getItem('easydx_taal') || ''; } catch (e) { taal = ''; }
  if (taal !== 'nl' && taal !== 'en') taal = /^nl\b/i.test(navigator.language || '') ? 'nl' : 'en';
  window.EASYDX_TAAL = taal;
  window.zetTaal = t => { try { localStorage.setItem('easydx_taal', t); } catch (e) {} location.reload(); };
  document.documentElement.lang = taal;
  // zwarte venster dezelfde taal laten spreken
  try { fetch('/taal', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({taal})}).catch(() => {}); } catch (e) {}
  if (taal === 'nl') { window.T = s => s; return; }

  // ---------------------------------------------------------------- woordenboek NL → EN
  const W = {
    // algemeen / knoppen
    'Sneltoetsen': 'Keyboard shortcuts',
    'Eerst NVDA plus spatie voor de focusmodus, of ga met Tab naar het frontpaneel. Pijl links en rechts: afstemmen. Pijl omhoog en omlaag: volume. Cijfers typen en Enter: frequentie invoeren, onder 500 is megahertz. B: band kiezen. M: mode kiezen. F: filter kiezen. S: stap kiezen. In een kieslijst: pijltjes en Enter, Escape sluit. I: alle gegevens voorlezen. R: RDS voorlezen. G: signaalsterkte voorlezen. Page Up en Page Down: volgende of vorige band.':
      'First NVDA plus space for focus mode, or Tab to the front panel. Left and right arrow: tune. Up and down arrow: volume. Type digits and Enter: enter a frequency, below 500 means megahertz. B: choose band. M: choose mode. F: choose filter. S: choose step. In a list: arrows and Enter, Escape closes. I: read all data. R: read RDS. G: read signal strength. Page Up and Page Down: next or previous band.',
    'LOGGEN': 'LOG IT', 'MEER': 'MORE', 'UIT': 'OFF', 'AAN': 'ON',
    'STAP': 'STEP', 'WIEL · ◂ ▸ · SLEPEN': 'WHEEL · ◂ ▸ · DRAG', 'VERDER': 'NEXT', 'OVERSLAAN': 'SKIP',
    'ALTIJD OVERSLAAN': 'ALWAYS SKIP', 'SCANNER UIT': 'SCANNER OFF', 'WATERVAL': 'WATERFALL',
    'SLUITEN': 'CLOSE', 'OPSLAAN': 'SAVE', 'ANNULEREN': 'CANCEL', 'LATER': 'LATER', 'ZOEK': 'SEARCH',
    'WISSEN': 'CLEAR', 'ZET': 'SET', 'DRAAI': 'TURN', 'STOP': 'STOP', 'VERBINDEN': 'CONNECT', 'VERNIEUW': 'REFRESH',
    'GEBRUIKEN': 'USE', 'NAAM': 'RENAME', 'GEWIST': 'CLEARED', 'FREQUENTIE': 'FREQUENCY', 'STERKTE': 'STRENGTH',
    'ALLEEN': 'ONLY', 'POST': 'POST',
    // display
    'FILTERS:': 'FILTERS:', 'BRON:': 'SOURCE:', 'ZENDER:': 'STATION:', 'STORINGSMETER:': 'NOISE METER:',
    'ZWAAI:': 'DEVIATION:', 'MODULATIE:': 'MODULATION:', 'geen ruisfilters aan': 'no noise filters on',
    'LG': 'LW', 'MG': 'MW', 'KG': 'SW', 'Omroep LG / MG / KG': 'Broadcast LW / MW / SW', 'LUCHTVAART': 'AIRBAND', 'MIL LUCHTVAART': 'MIL AIRBAND', 'MARIFOON': 'MARINE', 'SCHEEPVAART': 'MARITIME HF', 'KANAAL': 'CHANNEL',
    'Ontvanger': 'Receiver', 'Stap': 'Step', 'Signaal': 'Signal', 'Stereo': 'Stereo', 'stereo zwak': 'weak stereo',
    'Programmasoort': 'Programme type', 'Radiotekst': 'Radio text', 'Tekst': 'Text', 'Morse': 'Morse',
    'Zendmast': 'Transmitter site', 'Misschien': 'Maybe', 'Past bij de rotorstand': 'Matches the rotator position', 'Volume': 'Volume', 'Scanner': 'Scanner',
    'gestopt op een signaal': 'stopped on a signal', 'Opname': 'Recording',
    'zenders op deze frequentie, welke nu uitzendt is onbekend': 'stations on this frequency, which one is on air now is unknown',
    'Ontvanger aan': 'Receiver on', 'Ontvanger uit': 'Receiver off',
    '. Kieslijst: Enter of B': '. List: Enter or B', '. Kieslijst: Enter of M': '. List: Enter or M',
    '. Kieslijst: Enter of F': '. List: Enter or F', '. Kieslijst: Enter of S': '. List: Enter or S',
    '. Pijl omhoog of omlaag': '. Arrow up or down',
    'AUTO-mode aan: de ontvanger herkent zelf AM / FM / USB / LSB en schakelt om': 'AUTO mode on: the receiver detects AM / FM / USB / LSB by itself and switches',
    '(niet in': '(not in', 'Klik = AUTO uit': 'Click = AUTO off',
    'Klik = AUTO-mode aan (zelf AM / FM / USB / LSB herkennen)': 'Click = AUTO mode on (detect AM / FM / USB / LSB by itself)',
    'geen DAB-signaal op dit kanaal': 'no DAB signal on this channel', 'zoeken…': 'searching…',
    'Klik voor de zenderlijst': 'Click for the station list', 'morse ontvangen…': 'receiving morse…',
    'geen morse (stem af op de toon)': 'no morse (tune to the tone)',
    'telex ontvangen…': 'receiving telex…', 'geen telex (stem af tussen de twee tonen)': 'no telex (tune between the two tones)',
    'Telex naar tekst': 'Telex to text', 'Klik = tekst wissen': 'Click = clear text', 'Vastgezet met een klik (wisselt niet meer). Klik nog eens = weer wisselen tussen de gelogde zenders.': 'Fixed with a click (no longer switches). Click again = switch between the logged stations again.', 'Klik = deze zender vastzetten (bijv. voor een video-opname)': 'Click = keep this station on screen (e.g. for a video recording)', 'goed': 'good', 'Telex': 'Telex',
    'zoeken': 'searching', 'geen twee tonen gevonden': 'no two tones found', 'geen telex-snelheid herkend': 'no telex speed recognised',
    'geen leesbare telex (versleuteld of geen start-stop)': 'no readable telex (encrypted or not start-stop)',
    'kHz / MHz / kanaal': 'kHz / MHz / channel', 'STAP KANAAL': 'STEP CHANNEL', 'WAL': 'SHORE',
    'wacht op ATIS van een schip': 'waiting for ATIS from a ship',
    'ATIS en DSC van schepen': 'ATIS and DSC from ships', 'ontvangen': 'received', 'kanaal': 'channel',
    'Klik = lijst wissen': 'Click = clear list', 'logboek: map atislog': 'log: folder atislog',
    'wacht op AIS van een schip': 'waiting for AIS from a ship',
    'NAVTEX ontvangen…': 'NAVTEX received…', 'wacht op NAVTEX (stem precies af)': 'waiting for NAVTEX (tune exactly)', 'NAVTEX: scheepvaartberichten': 'NAVTEX: maritime safety messages', 'Nu': 'Now', 'logboek: map navtexlog': 'log: folder navtexlog', 'wacht op DSC (stem precies af)': 'waiting for DSC (tune exactly)',
    'navigatiewaarschuwing': 'navigational warning', 'stormwaarschuwing': 'meteorological warning', 'ijsbericht': 'ice report', 'zoek en redding / piraterij': 'search and rescue / piracy', 'weerbericht': 'weather forecast', 'loodsdienst': 'pilot service', 'satellietnavigatie': 'satellite navigation', 'andere navigatiehulp': 'other navaids', 'navigatiewaarschuwing (aanvulling)': 'navigational warning (additional)', 'geen berichten': 'no messages', 'AIS van schepen': 'AIS from ships', 'schepen': 'ships', 'berichten': 'messages', 'logboek: map aislog': 'log: folder aislog',
    'visserij': 'fishing', 'sleepboot': 'tug', 'baggeraar': 'dredger', 'zeiljacht': 'sailing yacht', 'plezierjacht': 'pleasure craft', 'loodsboot': 'pilot', 'reddingsboot (SAR)': 'SAR', 'havendienst': 'port tender', 'politie': 'law enforcement', 'passagiersschip': 'passenger', 'vrachtschip': 'cargo', 'tanker': 'tanker', 'snel vaartuig': 'high speed craft', 'boei/baken': 'aid to navigation', 'walstation': 'base station', 'marine': 'military', 'duikschip': 'diving', 'ambulance': 'medical',
    'NOOD': 'DISTRESS', 'ALLE SCHEPEN': 'ALL SHIPS', 'INDIVIDUEEL': 'INDIVIDUAL', 'GROEP': 'GROUP', 'GEBIED': 'AREA',
    'routine': 'routine', 'veiligheid': 'safety', 'spoed': 'urgency', 'nood': 'distress',
    'spraak (FM)': 'voice (FM)', 'spraak (AM)': 'voice (AM)', 'niet beschikbaar': 'unable to comply', 'einde oproep': 'end of call',
    'bevestiging nood': 'distress acknowledgement', 'doorgifte nood': 'distress relay', 'positie': 'position', 'geen informatie': 'no information',
    'brand/explosie': 'fire/explosion', 'water maken': 'flooding', 'aanvaring': 'collision', 'aan de grond': 'grounding',
    'slagzij/omslaan': 'listing/capsizing', 'zinken': 'sinking', 'stuurloos': 'disabled and adrift', 'onbekend': 'undesignated',
    'schip verlaten': 'abandoning ship', 'piraterij': 'piracy', 'man over boord': 'man overboard',
    'signaal kwijt – zoeken': 'signal lost – searching', 'geen toon gevonden': 'no tone found',
    'ontvangen…': 'receiving…', 'Noise blanker uit': 'Noise blanker off', 'geen RDS': 'no RDS',
    'Gestopt op een signaal – knoppen onder het display: VERDER / OVERSLAAN / ALTIJD OVERSLAAN': 'Stopped on a signal – buttons below the display: NEXT / SKIP / ALWAYS SKIP',
    'Scanner zoekt…': 'Scanner searching…', 'Afstemknop draaien = verder zoeken, die kant op': 'Turn the tuning knob = keep searching in that direction',
    'Modulatiemeter (kHz zwaai): totaal (piek, 1 s vastgehouden; 75 kHz = 100%, rood = erboven) ·': 'Modulation meter (kHz deviation): total (peak, held 1 s; 75 kHz = 100%, red = above) ·',
    'P = pilottoon (normaal ±6,75 kHz) · RDS = RDS-draaggolf (normaal ±2–4 kHz)': 'P = pilot tone (normally ±6.75 kHz) · RDS = RDS subcarrier (normally ±2–4 kHz)',
    'Gemeten op het brede signaal (±140 kHz), los van het FILTER dat je hoort; een sterke buurzender op 100 kHz kan de waarden opdrijven.': 'Measured on the wide signal (±140 kHz), independent of the FILTER you hear; a strong neighbour 100 kHz away can push the values up.',
    'Zwak signaal (S/N onder 15 dB): de ruis telt mee, waarden zijn te hoog': 'Weak signal (S/N below 15 dB): noise counts too, values are too high',
    'AM-modulatiediepte (klik = storingsmeter)': 'AM modulation depth (click = noise meter)',
    'Bovenste balk + neg = negatieve piek: hoe ver de draaggolf naar nul zakt (100% = volledig gemoduleerd, meer kan niet).': 'Top bar + neg = negative peak: how far the carrier drops towards zero (100% = fully modulated, no more is possible).',
    'Onderste balk + pos = positieve piek boven de draaggolf (boven 100% kan, maar vervormt in veel ontvangers). Schaal 0-140%, rood boven 100%. SCOOP = modulatie als beeld.': 'Bottom bar + pos = positive peak above the carrier (above 100% is possible, but distorts in many receivers). Scale 0-140%, red above 100%. SCOPE = modulation as a picture.',
    'Piek 1 seconde vastgehouden.': 'Peak held for 1 second.',
    'Zwak signaal (S/N onder 25 dB): de ruis telt mee, waarden zijn te hoog': 'Weak signal (S/N below 25 dB): noise counts too, values are too high',
    'Storingsmeter (klik = AM-modulatiemeter in %)': 'Noise meter (click = AM modulation meter in %)',
    'vloeiend scrollen': 'smooth scrolling', 'SCOOP': 'SCOPE',
    'In DAB kiest de FILTER-knop de vorige of volgende zender. Draai eraan, of klik op de DAB-regel voor de zenderlijst.': 'In DAB the FILTER knob selects the previous or next station. Turn it, or click the DAB line for the station list.',
    'In de DAB-band is de mode altijd DAB. Kies met BAND een andere band.': 'In the DAB band the mode is always DAB. Use BAND to choose another band.',
    'WFM alleen boven 64 MHz (FM, 3,5m)': 'WFM only above 64 MHz (FM, 3.5m)',
    'Amateur': 'Amateur', 'Omroep MG / KG': 'Broadcast MW / SW', 'CB, VHF en UHF': 'CB, VHF and UHF',
    'Band kiezen': 'Choose band', 'BAND kiezen': 'Choose BAND', 'MODE kiezen': 'Choose MODE', 'STAP kiezen': 'Choose STEP', 'Mode kiezen': 'Choose mode', 'Filter kiezen': 'Choose filter', 'Stap kiezen': 'Choose step',
    'In WFM: klik om de squelch aan/uit te zetten': 'In WFM: click to switch the squelch on/off',
    'In WFM en AM (luchtvaart): klik om de squelch aan/uit te zetten': 'In WFM and AM (airband): click to switch the squelch on/off',
    '◀ nu': '◀ now', 'Geen dongle geopend': 'No dongle opened', 'grote kans': 'high chance',
    '– klik voor details': '– click for details', 'Nog geen tropo-verwachting': 'No tropo forecast yet',
    'Nog geen gegevens (internet nodig).': 'No data yet (internet needed).',
    ') – klik voor het venster ROTOR': ') – click for the ROTOR window',
    'niet in DAB': 'not in DAB', 'wachten…': 'waiting…', 'alleen in AM en SAM': 'only in AM and SAM',
    'te zwak: S/N onder 10 dB, je ziet vooral ruis': 'too weak: S/N below 10 dB, you mostly see noise',
    '· zwak signaal: ruis telt mee': '· weak signal: noise counts too',
    'Frequentie in kHz of MHz': 'Frequency in kHz or MHz',
    'Venster verslepen: hier vasthouden en schuiven · dubbelklik = terug naar het midden': 'Move window: hold here and drag · double-click = back to the centre',
    'Geen verbinding met het programma – draait ontvanger.py nog?': 'No connection with the program – is EasyDX still running?',
    'EasyDX ontvangst': 'EasyDX reception',
    // venster MODULATIESCOOP / WATERVAL / SCAN
    'MODULATIESCOOP': 'MODULATION SCOPE', 'OMHULLENDE (± 40 ms)': 'ENVELOPE (± 40 ms)', 'TRAPEZIUM': 'TRAPEZOID',
    'Omhullende: middenlijn = nul (100% negatief), buitenste stippellijnen = 100% positief. Trapezium: linker stippellijn = 100% negatief, rechter = 100% positief. Raakt de omhullende de middenlijn of klapt het trapezium links om, dan stuurt de zender over. Alleen in AM en SAM.':
      'Envelope: centre line = zero (100% negative), outer dotted lines = 100% positive. Trapezoid: left dotted line = 100% negative, right = 100% positive. If the envelope touches the centre line or the trapezoid folds over on the left, the station is overmodulating. Only in AM and SAM.',
    'INZOOMEN +': 'ZOOM IN +', 'UITZOOMEN −': 'ZOOM OUT −',
    'Klik in de waterval = daarheen afstemmen · rode lijn = afgestemd, grijs vlak = filter · venster verslepen aan de kopregel': 'Click in the waterfall = tune there · red line = tuned, grey area = filter · drag the window by its title bar',
    'BANDSCAN': 'BAND SCAN',
    'Zoekt draaggolven in de huidige band. Klik op een regel om te luisteren ·': 'Searches for carriers in the current band. Click a line to listen ·',
    'zet het station in je geheugens · S/N≈ is een schatting voor AM met 6 kHz filter (in WFM: zenders van ~150 kHz breed) · MG: "raster" = afwijking van het 9 kHz-raster (handig bij LPAM)':
      'puts the station in your memories · S/N≈ is an estimate for AM with a 6 kHz filter (in WFM: stations ~150 kHz wide) · MW: "grid" = offset from the 9 kHz grid (useful for LPAM)',
    'Zoekt draaggolven in de huidige band. Klik op een regel om te luisteren · +MEM zet het station in je geheugens · S/N≈ is een schatting voor AM met 6 kHz filter (in WFM: zenders van ~150 kHz breed) · MG: "raster" = afwijking van het 9 kHz-raster (handig bij LPAM)':
      'Searches for carriers in the current band. Click a line to listen · +MEM puts the station in your memories · S/N≈ is an estimate for AM with a 6 kHz filter (in WFM: stations ~150 kHz wide) · MW: "grid" = offset from the 9 kHz grid (useful for LPAM)',
    'Zoekt op alle DAB-kanalen 5A–13F naar ensembles (duurt ongeveer een minuut). Klik op een regel om te luisteren · TII = welke zendmast (main/sub)':
      'Searches all DAB channels 5A–13F for ensembles (takes about a minute). Click a line to listen · TII = which transmitter (main/sub)',
    'Nog geen scan gedaan.': 'No scan done yet.', 'Frequentie': 'Frequency', 'Sterkte': 'Strength', 'Raster': 'Grid',
    'START SCAN': 'START SCAN', 'OVERSLAAN WISSEN': 'CLEAR SKIP LIST', 'GEVOELIG': 'SENSITIVE',
    'GEVOELIG AAN': 'SENSITIVE ON', 'GEVOELIG UIT': 'SENSITIVE OFF', 'SORTEER': 'SORT',
    // venster DONGLE
    'Er zijn meer dongles aangesloten. Kies welke de ontvanger gebruikt (wordt onthouden):': 'More than one dongle is connected. Choose which one the receiver uses (remembered):',
    'Goedkope stickjes hebben een minder nauwkeurig kristal en zitten er een paar kHz naast. Stem af op de': 'Cheap sticks have a less accurate crystal and can be a few kHz off. Tune to the',
    'juiste frequentie': 'correct frequency',
    'van een sterke zender (bijv. een FM-zender op 107,7 of een AM-zender op 1008 kHz) –': 'of a strong station (e.g. an FM station on 107.7 or an AM station on 1008 kHz) –',
    'eerst op de afstemindicator klikken – en klik dan op KALIBREREN. De afwijking wordt per dongle onthouden. Laat een stickje eerst een kwartiertje warm worden. Bij de V4 is dit meestal niet nodig.':
      'click the tuning indicator first – and then click CALIBRATE. The offset is remembered per dongle. Let a stick warm up for a quarter of an hour first. With the V4 this is usually not needed.',
    'KALIBREREN OP DEZE ZENDER': 'CALIBRATE ON THIS STATION', 'CORRECTIE WISSEN': 'CLEAR CORRECTION',
    'EIGEN LUISTERPOST…': 'MY LISTENING POST…',
    'Naam op het paneel en je woonplaats (voor afstand en richting naar de zenders)': 'Name on the panel and your home town (for distance and bearing to stations)',
    'ROTORBESTURING…': 'ROTOR CONTROL…',
    'Antennerotor via de pc (PstRotator, Hamlib rotctld) – alleen nodig als je rotor een computeraansluiting heeft': 'Antenna rotator via the PC (PstRotator, Hamlib rotctld) – only needed if your rotator has a computer connection',
    'IQ-OPNAME 20 s': 'IQ RECORDING 20 s',
    '→ LOG': '→ LOG', 'Station, locatie, richting en afstand invullen in het DX-logboek (opslaan doe je zelf)': 'Fill in station, location, bearing and distance in the DX log (you save it yourself)',
    'Ingevuld uit WIE IS DIT? – controleer de regel en klik op OPSLAAN.': 'Filled in from WHO IS THIS? – check the line and click SAVE.',
    'GELUID OOK NAAR:': 'AUDIO ALSO TO:', 'luidspreker': 'speaker', '● actief': '● active', '● niet actief': '● not active',
    'Dit is ook je gewone luidspreker: je hoort het geluid dan twee keer. Kies een virtuele kabel.': 'This is also your normal speaker: you will hear the audio twice. Choose a virtual cable.',
    "Voor decodeerprogramma's (FT8/WSPR met WSJT-X, RTTY/weerfax/NAVTEX met fldigi, SSTV, DRM): kies een virtuele kabel, bijv. CABLE Input (VB-Audio Virtual Cable), en kies in het decodeerprogramma als ingang CABLE Output. Het geluid gaat op vol niveau, los van de VOL-knop; je luidspreker blijft gewoon werken.":
      'For decoding programs (FT8/WSPR with WSJT-X, RTTY/weather fax/NAVTEX with fldigi, SSTV, DRM): choose a virtual cable, e.g. CABLE Input (VB-Audio Virtual Cable), and in the decoding program choose CABLE Output as input. The audio goes at full level, independent of the VOL knob; your speaker keeps working as normal.',
    'Neemt 20 seconden het ruwe signaal van de zender op (alleen WFM, ± 30 MB), om RDS op zwakke zenders te verbeteren. Niet verstemmen tijdens de opname.':
      'Records 20 seconds of the raw signal of the station (WFM only, ± 30 MB), to improve RDS on weak stations. Do not retune during the recording.',
    'Deze dongle heeft twee antenne-aansluitingen': 'This dongle has two antenna connectors',
    'Alleen aanvinken als je dongle een': 'Only tick this if your dongle has a',
    'tweede aansluiting voor middengolf en kortegolf': 'second connector for medium wave and short wave',
    'heeft (meestal "100 kHz – 30 MHz" of "HF" erbij). Een gewoon stickje met één aansluiting: vinkje': '(usually marked "100 kHz – 30 MHz" or "HF"). A normal stick with one connector: box',
    'Bias-T aan (stroom voor een LNA of actieve antenne)': 'Bias-T on (power for an LNA or active antenna)',
    'Zet 4,5 V op de antenne-aansluiting, voor een voorversterker (LNA) of actieve antenne die zo gevoed wordt.': 'Puts 4.5 V on the antenna connector, for a preamplifier (LNA) or active antenna powered this way.',
    'Alleen aanzetten als je antenne of versterker dat nodig heeft': 'Only switch it on if your antenna or amplifier needs it',
    ': een antenne zonder condensator ertussen (bijv. een loop of dipool die gelijkstroom kortsluit) kan de dongle dan te veel stroom laten leveren. Wordt onthouden.': ': an antenna without a capacitor in between (e.g. a loop or dipole that shorts DC) can make the dongle deliver too much current. Remembered.',
    'TAAL / LANGUAGE': 'TAAL / LANGUAGE',
    // venster EIGEN LUISTERPOST
    'EIGEN LUISTERPOST': 'MY LISTENING POST',
    'FACEBOOKGROEP EASYDX': 'EASYDX FACEBOOK GROUP', 'Vragen of ideeën? Kijk in de groep of stel je vraag daar': 'Questions or ideas? Have a look in the group or ask there (mainly Dutch, English welcome)',
    'DONGLE-DRIVER INSTALLEREN': 'INSTALL DONGLE DRIVER', 'DRIVER INSTALLEREN': 'INSTALL DRIVER',
    'De dongle is gevonden, maar Windows heeft er nog niet de juiste driver voor. Dit hoeft maar één keer.': 'The dongle has been found, but Windows does not have the right driver for it yet. This is needed only once.',
    'Klik hieronder op': 'Below, click', '. Windows vraagt om toestemming: klik op': '. Windows asks for permission: click', 'Ja': 'Yes',
    'Er opent een venster (Zadig). Daarin staat al': 'A window opens (Zadig). It already shows', 'met': 'with',
    'Klik in dat venster op de grote knop': 'In that window, click the big button', 'en wacht even.': 'and wait a moment.',
    'Daarna gaat EasyDX vanzelf verder. Gebeurt er na een minuut niets: haal de dongle eruit en steek hem er weer in.': 'EasyDX then continues by itself. Nothing happens after a minute? Unplug the dongle and plug it in again.',
    'Staat er in Zadig iets anders, zoals je muis of toetsenbord? Klik dan niet op Install Driver, maar sluit Zadig en kijk in de HANDLEIDING.': 'Does Zadig show something else, like your mouse or keyboard? Then do not click Install Driver; close Zadig and check the MANUAL.',
    'Zadig is gestart. Klik daar op Install Driver.': 'Zadig has started. Click Install Driver there.',
    'Geen toestemming gegeven. Klik nog een keer op DRIVER INSTALLEREN en kies Ja.': 'No permission given. Click INSTALL DRIVER again and choose Yes.',
    'Zadig niet gevonden. De downloadpagina wordt geopend: download Zadig en start het.': 'Zadig not found. The download page opens: download Zadig and start it.',
    'Geen verbinding met EasyDX.': 'No connection with EasyDX.', 'Even geduld…': 'Please wait…',
    'Welkom bij EasyDX! Vul eenmalig je naam en woonplaats in. Wijzigen kan later via de BRON-regel (venster DONGLE) → EIGEN LUISTERPOST.':
      'Welcome to EasyDX! Enter your name and home town once. You can change them later via the SOURCE line (DONGLE window) → MY LISTENING POST.',
    'Naam op het paneel': 'Name on the panel', 'Woonplaats': 'Home town',
    'Bijvoorbeeld DX LUISTERPOST en je woonplaats. Hooguit 28 tekens.': 'For example DX LISTENING POST and your town. At most 28 characters.',
    'Alleen de plaats wordt gebruikt (afgerond op ± 1 km), nooit je adres. Opzoeken gaat via OpenStreetMap; alleen de plaatsnaam gaat het internet op.':
      'Only the town is used (rounded to ± 1 km), never your address. Lookup goes via OpenStreetMap; only the place name goes onto the internet.',
    'plaatsnaam, of coördinaten zoals 52.37, 4.90': 'place name, or coordinates like 52.37, 4.90',
    'Gevonden plaatsen': 'Places found', 'In een testversie liggen de naam en de plaats vast.': 'In a test version the name and place are fixed.',
    '. Klik op OPSLAAN.': '. Click SAVE.', 'Zoeken…': 'Searching…',
    'plaatsen gevonden. De eerste is gekozen; klik een andere aan als die niet klopt.': 'places found. The first one is selected; click another one if it is wrong.',
    'Vul een naam in, bijvoorbeeld DX LUISTERPOST en je woonplaats.': 'Enter a name, for example DX LISTENING POST and your town.',
    'Klik eerst op ZOEK en kies je plaats.': 'First click SEARCH and choose your place.',
    // venster TROPO
    'Verwachting voor de komende 48 uur, per uur (experiment). Hoe hoger en feller het blokje, hoe groter de kans op tropo op FM en 3,5m.':
      'Forecast for the next 48 hours, per hour (experimental). The higher and brighter the bar, the bigger the chance of tropo on FM and 3.5m.',
    'geen': 'none', 'mogelijk': 'possible', 'waarschijnlijk': 'likely', 'grote kans (ducting)': 'high chance (ducting)',
    'TROPO! = nu een verre zender ontvangen': 'TROPO! = a distant station is being received now',
    'Lichtkrant': 'News ticker', 'bij verwachting "waarschijnlijk" of hoger': 'when the forecast is "likely" or higher',
    'bij een verre zender op FM/3,5m vanaf': 'for a distant station on FM/3.5m from',
    'LICHTKRANT WEER TONEN': 'SHOW TICKER AGAIN',
    'Hoe het werkt: EasyDX haalt elk uur gratis weergegevens op (Open-Meteo): temperatuur en vochtigheid tot ± 1,5 km hoogte. Daaruit rekent hij uit of er een inversielaag is waarlangs FM-signalen ver kunnen komen. Naar Open-Meteo gaat alleen je locatie, afgerond op ± 10 km. Het is een schatting met grove gegevens; vergelijk het met wat je echt hoort. Een verre zender wordt herkend aan RDS (PI-code) en de zendmastlijst.':
      'How it works: every hour EasyDX fetches free weather data (Open-Meteo): temperature and humidity up to ± 1.5 km altitude. From that it calculates whether there is an inversion layer along which FM signals can travel far. Only your location, rounded to ± 10 km, goes to Open-Meteo. It is an estimate based on coarse data; compare it with what you actually hear. A distant station is recognised by RDS (PI code) and the transmitter list.',
    'vandaag': 'today', 'morgen': 'tomorrow', 'nu': 'now',
    // venster ROTOR
    'Richting': 'Bearing', 'Noord ijken:': 'North calibration:', 'correctie 0°': 'correction 0°',
    'Loop (nulpunt dwars op de zender)': 'Loop (null at right angles to the station)',
    'Richtantenne (maximum naar de zender)': 'Beam antenna (maximum towards the station)',
    'Staat je rotor niet precies op het noorden? Stem af op een': 'Is your rotator not exactly aligned to north? Tune to a',
    'sterke zender waarvan de richting bekend is': 'strong station with a known bearing',
    '(staat op de ZENDER-regel, uit je DX-logboek of de zendmastlijst) en klik op NOORD IJKEN. De antenne gaat één keer rond (een loop een halve slag; met een loop alleen op MG/KG); bij een loop zoekt EasyDX het scherpe nulpunt (dat ligt dwars op de zender), bij een richtantenne het maximum. Het verschil wordt als correctie onthouden en geldt voor alle graden in EasyDX (de rotor zelf blijft hetzelfde).':
      '(shown on the STATION line, from your DX log or the transmitter list) and click NORTH CALIBRATION. The antenna turns once (a loop half a turn; with a loop only on MW/SW); with a loop EasyDX looks for the sharp null (which is at right angles to the station), with a beam for the maximum. The difference is remembered as a correction and applies to all bearings in EasyDX (the rotator itself stays the same).',
    'Verbinding': 'Connection', 'Geen rotorbesturing': 'No rotator control',
    'aanslag': 'end stop', 'noord (0°)': 'north (0°)', 'zuid (180°)': 'south (180°)', 'Aanslag:': 'End stop:',
    'waar je rotor begint en eindigt (meter helemaal links of rechts); bij veel Yaesu-rotors (zoals de G-400) is dat zuid.':
      'where your rotator starts and ends (meter fully left or right); on many Yaesu rotators (such as the G-400) that is south.',
    'Waar zit de aanslag (het begin- en eindpunt) van je rotor? Bijv. Yaesu G-400 vaak op zuid. Nodig om bij ZOEKEN en NOORD IJKEN zo weinig mogelijk te draaien':
      'Where is the end stop (start and end point) of your rotator? E.g. Yaesu G-400 often at south. Needed to turn as little as possible when searching and during north calibration',
    'Rechtstreeks via COM-poort (GS-232, bijv. ERC)': 'Directly via COM port (GS-232, e.g. ERC)',
    'Demo-rotor (proberen zonder rotor)': 'Demo rotator (try without a rotator)',
    'zet in PstRotator': 'in PstRotator switch', 'Setup → UDP Control': 'Setup → UDP Control',
    'aan; adres 127.0.0.1 (zelfde pc), poort 12000. PstRotator blijft je rotor gewoon besturen, EasyDX geeft alleen de richting door.':
      'on; address 127.0.0.1 (same PC), port 12000. PstRotator keeps controlling your rotator, EasyDX only passes on the bearing.',
    'standaardpoort 4533 (ook PstRotator kan zo\'n server zijn).': 'default port 4533 (PstRotator can also act as such a server).',
    'Rechtstreeks:': 'Direct:',
    'rotorinterface rechtstreeks aan de pc (bijv. ERC-M, ERC-DUO, ARS-USB, K3NG-Arduino); kies de COM-poort en de baudrate (meestal 9600). Geen ander rotorprogramma tegelijk open.':
      'rotator interface connected directly to the PC (e.g. ERC-M, ERC-DUO, ARS-USB, K3NG-Arduino); choose the COM port and the baud rate (usually 9600). No other rotator program open at the same time.',
    'Zoeken duurt ongeveer zo lang als je rotor nodig heeft voor één slag (bij een loop op MG/KG een halve slag); niet afstemmen tijdens het zoeken.':
      'Searching takes about as long as your rotator needs for one full turn (half a turn with a loop on MW/SW); do not tune while searching.',
    'ZOEK BESTE RICHTING': 'FIND BEST BEARING', 'ZOEK NULPUNT': 'FIND NULL', 'NOORD IJKEN': 'NORTH CALIBRATION',
    'Geen rotorbesturing ingesteld – kies hieronder een verbinding.': 'No rotator control set up – choose a connection below.',
    'Verbinden met': 'Connecting to', 'Verbinden…': 'Connecting…',
    'Stem eerst af op een zender waarvan de richting op de ZENDER-regel staat': 'First tune to a station whose bearing is shown on the STATION line',
    'COM-poort': 'COM port', 'Baudrate': 'Baud rate', 'Adres': 'Address', 'Poort': 'Port',
    'Nulpunt (zwakste signaal):': 'Null (weakest signal):', 'Aangepaste versie: iemand heeft de programmabestanden veranderd. Vragen hierover graag aan de maker van deze versie.': 'Modified version: someone has changed the program files. Please ask the maker of this version about it.', '(loop: voor en achter gelijk)': '(loop: front and back are the same)', 'Beste richting:': 'Best bearing:', 'Correctie': 'Correction',
    // venster DX-LOGBOEK
    'DX-LOGBOEK': 'DX LOG',
    // WIE IS DIT?
    'WIE IS DIT?': 'WHO IS THIS?', 'OOK NIET NU': 'ALSO NOT NOW', 'ALLEEN NU': 'ONLY NOW', '▶ LUISTER': '▶ LISTEN',
    'Land': 'Country', 'Taal': 'Language', 'Tijd (UTC)': 'Time (UTC)', 'Dagen': 'Days', 'Zendlocatie': 'Transmitter site',
    'Richting': 'Bearing', 'dagelijks': 'daily', 'Opzoeken …': 'Looking up …', 'Opzoeken lukte niet.': 'Lookup failed.',
    'Welke stations zenden uit op deze frequentie? (EiBi en andere openbare lijsten; nu in de lucht bovenaan). Sneltoets: W': 'Which stations broadcast on this frequency? (EiBi and other public lists; on air now at the top). Shortcut: W',
    'Ook de stations tonen die volgens het schema nu niet uitzenden': 'Also show stations that are not on air now according to the schedule',
    'Volgens het schema nu in de lucht': 'On air now according to the schedule', 'Geen (vaste) uitzendtijden bekend': 'No (fixed) broadcast times known',
    'Luisterpagina of website van de omroep: vergelijk met wat je hoort': "Broadcaster's listening page or website: compare with what you hear",
    'Zoek een livestream om te vergelijken': 'Search for a live stream to compare',
    'WIE IS DIT? werkt op langegolf, middengolf en kortegolf. Op FM toont de ZENDER-regel de zendmast via RDS.': 'WHO IS THIS? works on longwave, medium wave and shortwave. On FM the STATION line shows the transmitter via RDS.',
    'Geen stations op deze frequentie (± 1 kHz) in de lijst. Kijk online (links hieronder) of vul de naam zelf in.': 'No stations on this frequency (± 1 kHz) in the list. Look online (links below) or fill in the name yourself.',
    'Plaatscentrum van de vergunning, niet de exacte mast': 'Town centre of the licence, not the exact mast', 'Zelfde station via meer zendmasten; bovenaan de sterkste (vermogen en afstand samen)': 'Same station via several transmitters; the strongest (power and distance together) on top', 'omroep': 'broadcaster', 'utiliteit': 'utility', 'piraat': 'pirate',
    'Alles is al ingevuld met wat de ontvanger nu hoort; pas aan wat nodig is. Ken je de locatie van een piraat, typ dan de plaats: richting en afstand komen vanzelf mee (bekende plaats uit je logboek of Excel-lijst, anders opgezocht op de kaart). dBµV is een schatting uit de S-meter van de dongle.':
      'Everything is already filled in with what the receiver hears now; change what is needed. If you know the location of a pirate, type the place: bearing and distance follow automatically (known place from your log or Excel list, otherwise looked up on the map). dBµV is an estimate from the S-meter of the dongle.',
    'Datum': 'Date', 'Tijd': 'Time', 'Freq': 'Freq', 'Station': 'Station', 'Locatie': 'Location',
    'Operator': 'Operator', 'Opmerking': 'Remark', 'Afstand in km': 'Distance in km', 'Afstand km': 'Distance km',
    'Coördinaten van uit luisterpost': 'Bearing from listening post',
    'KOPIEER VOOR EXCEL': 'COPY FOR EXCEL', 'PLAATSEN UIT EXCEL': 'PLACES FROM EXCEL', 'ALLE BANDEN': 'ALL BANDS',
    'WIJZIGING OPSLAAN': 'SAVE CHANGE', 'KOPIEER NIEUWE REGELS': 'COPY NEW LINES', 'ZEKER?': 'SURE?',
    '– er zijn meer plaatsen met deze naam; klopt dit niet, typ er de provincie achter (bijv. "Noordwolde Friesland").': '– there are several places with this name; if this is wrong, add the region (e.g. "Newport Wales").',
    'Opzoeken lukte niet. Vul richting en afstand zelf in.': 'Lookup failed. Fill in bearing and distance yourself.',
    'Laatste regels uit alle banden': 'Latest lines from all bands', 'Laatste regels uit': 'Latest lines from',
    'Nog niets gelogd.': 'Nothing logged yet.', 'Nog niets gelogd in': 'Nothing logged yet in',
    '· aangepaste regel gekopieerd (in Excel over de oude regel plakken met Ctrl+V)': '· changed line copied (paste over the old line in Excel with Ctrl+V)',
    '. De oude versie staat in dxlog\\verwijderd.csv.': '. The old version is in dxlog\\verwijderd.csv.',
    '· gekopieerd: nu in Excel plakken met Ctrl+V, of later alles tegelijk met KOPIEER NIEUWE REGELS': '· copied: paste in Excel now with Ctrl+V, or later all at once with COPY NEW LINES',
    'Gekopieerd. Klik in Excel op de eerste lege cel onder "Datum" en druk Ctrl+V.': 'Copied. In Excel click the first empty cell under "Date" and press Ctrl+V.',
    'Kopiëren lukte niet in deze browser.': 'Copying did not work in this browser.',
    'Geen nieuwe regels: alles van deze band staat al in je Excel-lijst.': 'No new lines: everything from this band is already in your Excel list.',
    'Kopiëren naar het klembord lukte niet.': 'Copying to the clipboard failed.',
    ': ga in je Excel-lijst naar het tabblad van deze band, klik op de eerste lege rij en druk op Ctrl+V.': ': in your Excel list go to the tab of this band, click the first empty row and press Ctrl+V.',
    'Bezig met inlezen van': 'Reading', 'Typ een plaats bij Locatie: richting en afstand komen vanzelf.': 'Type a place under Location: bearing and distance follow automatically.',
    'Inlezen lukte niet.': 'Reading failed.', 'Kon het logboek niet laden.': 'Could not load the log.',
    'Klik = afstemmen op deze zender': 'Click = tune to this station',
    'Deze regel kopiëren voor Excel (daarna Ctrl+V)': 'Copy this line for Excel (then Ctrl+V)',
    'Deze regel kopiëren als tekst voor WhatsApp of Facebook (met km, MHz/kHz en dBµV)': 'Copy this line as text for WhatsApp or Facebook (with km, MHz/kHz and dBµV)',
    'Deze regel aanpassen': 'Edit this line', 'Deze regel verwijderen (twee keer klikken)': 'Delete this line (click twice)',
    'Kopieert de regel zo dat je hem direct in je eigen Excel-lijst kunt plakken (Ctrl+V)': 'Copies the line so you can paste it straight into your own Excel list (Ctrl+V)',
    'Eenmalig: plaatsen met richting en afstand uit je eigen Excel-lijst (.xlsx) inlezen. Je Excel-bestand zelf verandert niet.': 'One-off: read places with bearing and distance from your own Excel list (.xlsx). Your Excel file itself does not change.',
    'Alle regels van deze band die nog niet naar je Excel-lijst zijn gekopieerd in één keer op het klembord zetten (oudste eerst). Daarna in Excel op de eerste lege rij: Ctrl+V.':
      'Put all lines of this band that have not yet been copied to your Excel list on the clipboard at once (oldest first). Then in Excel on the first empty row: Ctrl+V.',
    // paneel gestopt
    'De ontvanger is gestopt': 'The receiver has stopped', 'Je kunt dit tabblad sluiten.': 'You can close this tab.',
    'Start je': 'If you start', 'opnieuw, dan gaat dit paneel vanzelf weer verder.': 'again, this panel will continue by itself.',
    // MEM / DAB
    'GEHEUGENS': 'MEMORIES', 'Huidige zender opslaan als:': 'Save current station as:', 'Naam': 'Name', 'Band': 'Band',
    'Mode': 'Mode', 'Filter': 'Filter', 'Zender': 'Station', 'Soort': 'Type', 'Kanaal': 'Channel', 'Zenders': 'Stations',
    'Naam wijzigen': 'Rename', 'Verwijderen': 'Delete', 'alle banden': 'all bands',
    'DAB-ZENDERS': 'DAB STATIONS', 'DAB-LOGBOEK': 'DAB LOG', 'DAB-SCAN': 'DAB SCAN',
    'Elk ontvangen ensemble, met tijd, SNR en TII (main/sub = welke zendmast). Opgeslagen in de map': 'Every received ensemble, with time, SNR and TII (main/sub = which transmitter). Saved in the folder',
    '(te openen in Excel).': '(can be opened in Excel).', '· kanaal': '· channel',
    'Nog geen zenders gevonden op dit kanaal.': 'No stations found on this channel yet.',
    'Nog niets gelogd op deze dag. Elk ontvangen ensemble komt hier vanzelf bij (ook bij een DAB-scan).': 'Nothing logged on this day yet. Every received ensemble is added here automatically (also during a DAB scan).',
    // storingslogboek
    'STORINGSLOGBOEK': 'NOISE LOG',
    'Storingsniveau naast het kanaal, omgerekend naar 1 kHz bandbreedte ·': 'Noise level next to the channel, converted to 1 kHz bandwidth ·',
    '· rode vlakken = tijdelijke storingsblokken · elke 10 seconden een meting': '· red areas = temporary noise blocks · one measurement every 10 seconds',
    'SAMENVATTING': 'SUMMARY', 'RUSTIGSTE UREN': 'QUIETEST HOURS', 'STORINGSBLOKKEN (TIJDELIJK)': 'NOISE BLOCKS (TEMPORARY)',
    'Nog geen metingen voor deze dag. Laat de ontvanger draaien; elke 10 seconden komt er een punt bij.': 'No measurements for this day yet. Leave the receiver running; a point is added every 10 seconds.',
    'Te weinig metingen (minimaal 2 minuten per uur).': 'Too few measurements (at least 2 minutes per hour).',
    'Geen tijdelijke storingsblokken gevonden.': 'No temporary noise blocks found.',
    'Vorige dag': 'Previous day', 'Volgende dag': 'Next day',
    // video
    'Deze browser kan geen schermopname maken': 'This browser cannot record the screen',
    'Video-opname geannuleerd': 'Video recording cancelled', 'Video wordt opgeslagen…': 'Saving video…',
    'Video opgeslagen: video\\': 'Video saved: video\\', 'Video kon niet worden opgeslagen': 'Video could not be saved',
    'Video-opname kon niet starten': 'Video recording could not start',
    // knoppen-uitleg (title / aria-label)
    'Melding wegklikken': 'Dismiss message',
    'Frontpaneel EasyDX. Pijl links en rechts afstemmen, B band, M mode, F filter, S stap, I gegevens voorlezen': 'EasyDX front panel. Left and right arrow to tune, B band, M mode, F filter, S step, I read data',
    'Rotor – klik voor het venster ROTOR': 'Rotator – click for the ROTOR window',
    'Tropo-verwachting – klik voor details': 'Tropo forecast – click for details',
    'Datum en tijd (staan ook in je video\'s). Klik: wisselen tussen eigen tijd en UTC': 'Date and time (also shown in your videos). Click: switch between local time and UTC',
    'Afstemindicator – klik om precies op de draaggolf af te stemmen': 'Tuning indicator – click to tune exactly to the carrier',
    'Afstemindicator, klik om precies af te stemmen': 'Tuning indicator, click to tune exactly',
    'Klik om een frequentie in te typen': 'Click to type a frequency',
    'Signaalsterkte – klik: wisselen tussen dBm, dBµV en S-punten': 'Signal strength – click: switch between dBm, dBµV and S-units',
    'Modulatiescoop openen': 'Open modulation scope',
    'Band (klik: kiesvenster, wiel of rechtermuisknop: draaien)': 'Band (click: list, wheel or right mouse button: turn)',
    'Mode (klik: kiesvenster, wiel of rechtermuisknop: draaien)': 'Mode (click: list, wheel or right mouse button: turn)',
    'Afstemstap': 'Tuning step', 'Omlaag afstemmen': 'Tune down', 'Omhoog afstemmen': 'Tune up',
    'Omlaag afstemmen (ingedrukt houden = doorlopen)': 'Tune down (hold = keep going)', 'Omlaag – ingedrukt houden = doorlopen': 'Down – hold = keep going',
    'Omhoog afstemmen (ingedrukt houden = doorlopen)': 'Tune up (hold = keep going)', 'Omhoog – ingedrukt houden = doorlopen': 'Up – hold = keep going',
    'Filterbreedte': 'Filter bandwidth', 'Volume (wiel, slepen, klik links/rechts, pijl omhoog/omlaag)': 'Volume (wheel, drag, click left/right, arrow up/down)',
    'Verder zoeken (zelfde richting)': 'Keep searching (same direction)',
    'Deze frequentie overslaan, alleen zolang de scanner nu loopt': 'Skip this frequency, only while the scanner is running now',
    'Deze frequentie altijd overslaan (blijft bewaard; wissen via SCAN → OVERSLAAN WISSEN)': 'Always skip this frequency (remembered; clear via SCAN → CLEAR SKIP LIST)',
    'Scanner uit': 'Scanner off', 'NB, noise blanker': 'NB, noise blanker',
    'Noise blanker: knipt korte tikken en knetters weg (pomp, schakelaars, bougies)': 'Noise blanker: cuts out short clicks and crackles (pumps, switches, spark plugs)',
    'Ruisonderdrukking: dempt het gelijkmatige geruis': 'Noise reduction: damps steady hiss',
    'Notch: haalt netbrom (50 Hz) en fluittonen automatisch weg, en de lage tonen onder 200 Hz. Uit = volle klank met bas': 'Notch: automatically removes mains hum (50 Hz) and whistles, and the low tones below 200 Hz. Off = full sound with bass',
    'Bandscan: zoekt alle stations in de huidige band · SCANNER: stopt bij signaal (loopt de scanner, dan zet deze knop hem uit)': 'Band scan: finds all stations in the current band · SCANNER: stops on a signal (if the scanner is running, this button switches it off)',
    'Waterval: het spectrum rond de afgestemde frequentie, als bewegend beeld – zwakke draaggolven zie je als strepen. Klik in de waterval = daarheen afstemmen': 'Waterfall: the spectrum around the tuned frequency as a moving picture – weak carriers show up as streaks. Click in the waterfall = tune there',
    'Geheugens: je favoriete stations': 'Memories: your favourite stations',
    'Opname (wav) van het geluid': 'Recording (wav) of the audio', 'Geluidsopname (wav)': 'Audio recording (wav)',
    'Video-opname van het frontpaneel met geluid (mp4)': 'Video recording of the front panel with audio (mp4)',
    'Storingslogboek: grafiek van het storingsniveau over de dag': 'Noise log: graph of the noise level over the day',
    'DX-logboek: gehoord station vastleggen (datum, tijd, freq, dBµV, station, locatie, richting, afstand)': 'DX log: record a station you heard (date, time, freq, dBµV, station, location, bearing, distance)',
    'Inzoomen: kleiner stuk band, zenders worden breder en fijner in beeld': 'Zoom in: smaller part of the band, stations appear wider and in more detail',
    'Uitzoomen: groter stuk band in beeld': 'Zoom out: larger part of the band in view',
    'Breedte automatisch per mode (MG/KG 100 kHz, FM 200 kHz, WFM 1 MHz)': 'Width automatic per mode (MW/SW 100 kHz, FM 200 kHz, WFM 1 MHz)',
    'Maakt de lijst leeg van frequenties die de scanner altijd overslaat (dubbelklik op SCANNER STOP)': 'Empties the list of frequencies the scanner always skips',
    'Loopt kanaal voor kanaal door de band (met de ingestelde STAP), stopt bij een signaal en zoekt verder als het signaal wegvalt': 'Steps channel by channel through the band (with the set STEP), stops on a signal and continues when the signal disappears',
    'GEVOELIG AAN: SCAN en SCANNER vinden ook zwakke zenders (scan duurt wat langer, af en toe een stoorpiekje in de lijst)': 'SENSITIVE ON: SCAN and SCANNER also find weak stations (scan takes a bit longer, an occasional spurious spike in the list)',
    'DX LUISTERPOST …': 'DX LISTENING POST …',
    'Weggeklikte tropo-meldingen in de lichtkrant weer tonen': 'Show dismissed tropo messages in the ticker again',
    'Draai naar de richting die op de ZENDER-regel staat (uit je DX-logboek of de zendmastlijst)': 'Turn to the bearing shown on the STATION line (from your DX log or the transmitter list)',
    'De antenne gaat in stappen één keer rond (een loop op MG/KG een halve slag) en meet onderweg de S/N; daarna draait hij naar de richting met de hoogste S/N en onthoudt die voor DRAAI NAAR ZENDER': 'The antenna turns once in steps (a loop on MW/SW half a turn) and measures the S/N on the way; then it turns to the bearing with the highest S/N and remembers it for TURN TO STATION',
    'Stem af op de stoorzender: de antenne gaat één keer rond (een loop op MG/KG een halve slag) en draait daarna naar de richting met het zwakste signaal (nulpunt)': 'Tune to the interfering station: the antenna turns once (a loop on MW/SW half a turn) and then turns to the bearing with the weakest signal (null)',
    // NVDA-lijst (labels)
    'Aan of uit': 'On or off', 'Klik: stereo / mono': 'Click: stereo / mono', 'niet': 'do not', 'uit': 'unticked', 'laten.': '.',
    'DRAAI NAAR ZENDER': 'TURN TO STATION', 'VERGEET GEMETEN': 'FORGET MEASURED', 'MPX-SPECTRUM': 'MPX SPECTRUM', 'even wachten …': 'one moment …', 'alleen in WFM (FM-omroep, 3,5m)': 'WFM only (FM broadcast, 3.5m)', 'MPX-spectrum openen: wat er in de FM-zender zit (pilot, stereo, RDS)': 'Open MPX spectrum: what is inside the FM signal (pilot, stereo, RDS)', 'Wat er in een FM-zender zit, van 0 tot 100 kHz. Mono-geluid (L+R) tot 15 kHz · pilottoon op 19 kHz (stereo aan) · stereo-informatie (L−R) van 23 tot 53 kHz · RDS op 57 kHz · daarboven soms extra datadiensten. Hoogte: zwaai ten opzichte van 75 kHz (0 dB = 75 kHz). Gemeten op het brede signaal; bij een zwakke zender zie je vooral ruis, een sterke buurzender kan meekomen. Alleen in WFM.': 'What is inside an FM signal, from 0 to 100 kHz. Mono audio (L+R) up to 15 kHz · pilot tone at 19 kHz (stereo on) · stereo information (L−R) from 23 to 53 kHz · RDS at 57 kHz · above that sometimes extra data services. Height: deviation relative to 75 kHz (0 dB = 75 kHz). Measured on the wide signal; with a weak station you mostly see noise, a strong neighbour may show up. WFM only.', 'KOPIEER ALLES': 'COPY ALL', 'Klik: wisselen tussen balken en wijzermeter': 'Click: switch between bars and needle meter', 'Wijzermeter S-meter': 'Needle S-meter', 'PLAATS ONZEKER – NOG EEN KLIK = TOCH OPSLAAN': 'PLACE UNCERTAIN – CLICK AGAIN = SAVE ANYWAY',
    'De gemeten beste richting voor deze zender vergeten; DRAAI NAAR ZENDER gebruikt dan weer de richting naar de zender': 'Forget the measured best bearing for this station; TURN TO STATION then uses the bearing to the station again',
    'Draai naar de richting die op de ZENDER-regel staat (uit je DX-logboek of de zendmastlijst). Op FM/VHF is de beste richting vaak anders: gebruik ZOEK BESTE RICHTING, dan onthoudt EasyDX die voor deze zender': 'Turn to the bearing shown on the STATION line (from your DX log or the transmitter list). On FM/VHF the best bearing is often different: use FIND BEST BEARING and EasyDX will remember it for this station',
    'Noord ijken met een loop kan alleen op middengolf/kortegolf (onder 30 MHz): stem af op een sterke MG- of KG-zender waarvan de richting bekend is': 'North calibration with a loop only works on medium wave/shortwave (below 30 MHz): tune to a strong MW or SW station whose bearing is known',
    'Noord ijken met een loop kan alleen op middengolf/kortegolf (onder 30 MHz): stem af op een sterke MG- of KG-zender waarvan de richting bekend is.': 'North calibration with a loop only works on medium wave/shortwave (below 30 MHz): tune to a strong MW or SW station whose bearing is known.', 'NOORD IJKEN OP DEZE ZENDER': 'NORTH CALIBRATION ON THIS STATION',
    'DX LUISTERPOST': 'DX LISTENING POST', 'DAB ensemble': 'DAB ensemble', 'DAB zender': 'DAB station', 'PI-code': 'PI code', 'RDS zender': 'RDS station',
    'Ontvanger: uit': 'Receiver: off',
    'NB aan': 'NB on', 'NB uit': 'NB off', 'NR aan': 'NR on', 'NR uit': 'NR off', 'NOTCH aan': 'NOTCH on', 'NOTCH uit': 'NOTCH off',
    'In gebruik': 'In use', 'DAB-zender': 'DAB station', 'Frequentiecorrectie': 'Frequency correction', 'Frequentiecorrectie:': 'Frequency correction:',
    'kort gemeten': 'measured briefly',
    // meldingen van het programma zelf
    'Opstarten…': 'Starting…', 'Band wisselen…': 'Changing band…', 'DAB-demozender wordt gemaakt…': 'Creating DAB demo station…',
    'Scan afgebroken': 'Scan aborted', 'Herhaalde fout – ontvanger opnieuw gestart (zie zwarte venster)': 'Repeated error – receiver restarted (see the black window)',
    'Kalibreren: stem af op een sterke zender (FM of AM) – de afstemindicator moet iets tonen': 'Calibrate: tune to a strong station (FM or AM) – the tuning indicator must show something',
    'IQ-opname werkt alleen in WFM (FM-band en 3,5m)': 'IQ recording only works in WFM (FM band and 3.5m)',
    'IQ-opname afgebroken (verstemd)': 'IQ recording aborted (retuned)', 'IQ-opname wordt opgeslagen…': 'Saving IQ recording…',
    'Driver ontbreekt → Zadig (HANDLEIDING)': 'Driver missing → Zadig (MANUAL)',
    'Geen toegang → ander SDR-programma dicht': 'No access → close other SDR program',
    'Dongle bezet → ander SDR-programma dicht': 'Dongle busy → close other SDR program',
    'Dongle weggevallen → andere USB-poort': 'Dongle lost → other USB port',
    'Dongle niet gevonden → andere USB-poort': 'Dongle not found → other USB port',
    'USB-fout → andere USB-poort': 'USB error → other USB port',
    'Geen video-opname actief': 'No video recording active',
    'Geen RTL-SDR gevonden. Zit de dongle in de USB-poort en is de WinUSB-driver (Zadig) geïnstalleerd?': 'No RTL-SDR found. Is the dongle in the USB port and is the WinUSB driver (Zadig) installed?',
    'Onbekend bestand.': 'Unknown file.', 'Regel niet gevonden (al verwijderd?).': 'Line not found (already deleted?).',
    'Regel is intussen veranderd; open het venster opnieuw en probeer nog eens.': 'The line has changed in the meantime; reopen the window and try again.',
    'Wijzigen lukte niet (staat het bestand open in Excel?).': 'Editing failed (is the file open in Excel?).',
    'Verwijderen lukte niet (staat het bestand open in Excel?).': 'Deleting failed (is the file open in Excel?).',
    'Dit lijkt geen Excel-bestand (.xlsx). Sla de lijst in Excel op als .xlsx en probeer opnieuw.': 'This does not look like an Excel file (.xlsx). Save the list in Excel as .xlsx and try again.',
    'Geen plaatsnaam.': 'No place name.', 'Opzoeken lukte niet (geen internet?). Vul richting en afstand zelf in.': 'Lookup failed (no internet?). Fill in bearing and distance yourself.',
    'Ongeldige richting': 'Invalid bearing', 'Ongeldige correctie': 'Invalid correction', 'Bestand leeg of te groot.': 'File empty or too large.',
    'Niet gevonden. Controleer de spelling of typ de provincie erachter.': 'Not found. Check the spelling or add the region.',
    'Typ je woonplaats.': 'Type your home town.', 'Ongeldige invoer.': 'Invalid input.', 'Ongeldig verzoek.': 'Invalid request.',
    'In een testversie liggen naam en plaats vast.': 'In a test version the name and place are fixed.', 'Vul een naam in.': 'Enter a name.',
    'Onmogelijke coördinaten.': 'Impossible coordinates.', 'Kies eerst je woonplaats.': 'First choose your home town.',
    'Geen antwoord van PstRotator – draait hij, en staat Setup → UDP Control aan?': 'No answer from PstRotator – is it running, and is Setup → UDP Control on?',
    'rotctld heeft de verbinding verbroken': 'rotctld closed the connection',
    "Onderdeel 'pyserial' ontbreekt – start installeer.bat één keer opnieuw": "Component 'pyserial' is missing – run installeer.bat once more",
    'Geen (bruikbaar) antwoord van de rotorinterface – juiste COM-poort en baudrate?': 'No (usable) answer from the rotator interface – correct COM port and baud rate?',
    'Zoeken afgebroken: er werd afgestemd of van mode gewisseld.': 'Search aborted: the frequency or mode was changed.',
    'Te weinig metingen – draaide de rotor wel?': 'Too few measurements – did the rotator turn?',
    'Uit logboek': 'From log', 'op raster': 'on grid', 'zoekt': 'searching', 'loopt': 'running',
    'Frequentie:': 'Frequency:',
    // ISS (SSTV, 1.16.23-ISS1)
    'ISS AAN': 'ISS ON', 'ISS UIT': 'ISS OFF', 'MAP MET PLAATJES': 'FOLDER WITH PICTURES',
    'Opent de map met ontvangen plaatjes in de Verkenner': 'Opens the folder with received pictures in Explorer',
    'ISS-plaatje': 'ISS picture', 'Nu': 'Now', 'Doppler': 'Doppler', 'Volgende overkomst': 'Next pass',
    'Volgende goede (30° of hoger)': 'Next good one (30° or higher)',
    'Overkomsten boven je woonplaats (tijden van je pc)': 'Passes over your home town (times of your PC)',
    'Dag': 'Day', 'Op': 'Rise', 'Hoogste': 'Highest', 'Onder': 'Set', 'Hoogte': 'Elevation', 'Van → naar': 'From → to',
    'Nog geen plaatje. Tijdens een overkomst verschijnt het hier regel voor regel.': 'No picture yet. During a pass it appears here line by line.',
    'Nog geen plaatjes bewaard.': 'No pictures saved yet.',
    'Ontvangen plaatjes (klik = groot tonen)': 'Received pictures (click = show large)', 'bewaard in de map': 'saved in the folder',
    'baangegevens ophalen…': 'fetching orbit data…', 'geen baangegevens': 'no orbit data',
    'geen baangegevens – internet nodig': 'no orbit data – internet needed',
    'ISS: voor de overkomsten zijn baangegevens van internet nodig': 'ISS: the passes need orbit data from the internet',
    'Klik = ISS-venster': 'Click = ISS window',
    'afgestemd op een andere frequentie – klik op de knop ISS': 'tuned to another frequency – click the button ISS',
    'geen overkomst in de komende dagen': 'no pass in the coming days',
    'ISS: afstemmen op 437,550 MHz (NFM) met automatische dopplercorrectie, de volgende overkomst en SSTV-plaatjes (Robot 36) – antenne voor 70 cm nodig (bijv. de discone)':
      'ISS: tune to 437.550 MHz (NFM) with automatic Doppler correction, the next pass and SSTV pictures (Robot 36) – antenna for 70 cm needed (e.g. a discone)',
    'Antenne voor 70 cm aansluiten (bijv. de discone). EasyDX regelt de frequentie zelf bij (doppler) en zet de squelch open. Het ISS zendt alleen tijdens een ARISS-SSTV-actie; na elk plaatje (± 36 s) is het meestal twee minuten stil. Afstemmen of een andere band kiezen = ISS uit. Ook leuk: REC aanzetten, dan heb je het geluid van de overkomst als opname.':
      'Connect an antenna for 70 cm (e.g. a discone). EasyDX corrects the frequency itself (Doppler) and opens the squelch. The ISS only transmits during an ARISS SSTV event; after each picture (about 36 s) it is usually quiet for two minutes. Tuning or choosing another band = ISS off. Also nice: switch on REC, then you have the audio of the pass as a recording.',
    // luchtvaart: 8,33 kHz en VERZAMELEN
    'VERZAMELEN…': 'COLLECT…', 'LUCHTVAART VERZAMELEN': 'AIRBAND COLLECT', 'START': 'START',
    'OPSLAAN CSV': 'SAVE CSV', 'KOPIEER VOOR ARC260': 'COPY FOR ARC260', 'LIJST WISSEN': 'CLEAR LIST', 'NIEUWE LIJST': 'NEW LIST', 'Frequentie voor de scanner': 'Frequency for the scanner',
    'Nieuwe lijst beginnen? De oude lijst is dan weg.': 'Start a new list? The old list will be gone.',
    '1. START \u00a0·\u00a0 2. laat het een tijdje lopen (je hoort dan niets) \u00a0·\u00a0 3. STOP \u00a0·\u00a0 4. KOPIEER VOOR ARC260 en in ARC260 plakken met Ctrl+V':
      '1. START \u00a0·\u00a0 2. let it run for a while (you hear nothing meanwhile) \u00a0·\u00a0 3. STOP \u00a0·\u00a0 4. COPY FOR ARC260 and paste into ARC260 with Ctrl+V',
    'SORTEER: VAAKST': 'SORT: MOST HEARD', 'Scanner-frequentie': 'Scanner frequency', 'Kanaalnaam': 'Channel name',
    'Gezien': 'Seen', 'Max S/N≈': 'Max S/N≈', 'Laatst': 'Last', 'offset': 'offset',
    'altijd aan': 'always on', '● verzamelt': '● collecting', 'Eerste ronde bezig…': 'First round in progress…',
    'Nog niets verzameld. Kies BAND LUCHTVAART (AM), sluit de antenne voor VHF aan en klik op START.':
      'Nothing collected yet. Choose BAND AIRBAND (AM), connect the VHF antenna and click START.',
    'Verzamellijst wissen en opnieuw beginnen?': 'Clear the collected list and start again?',
    'Opslaan lukte niet': 'Saving failed', 'Kopiëren naar het klembord lukte niet': 'Copying to the clipboard failed',
    'Alleen in de band LUCHTVAART, mode AM': 'Only in the AIRBAND band, mode AM',
    'Luchtvaart: de hele band steeds opnieuw afzoeken en bijhouden welke kanalen er gebruikt worden – lijst voor je scanner':
      'Airband: search the whole band over and over and keep track of which channels are used – a list for your scanner',
    'Slaat de lijst op als CSV-bestand (Excel) in de map luchtvaart': 'Saves the list as a CSV file (Excel) in the folder luchtvaart',
    'Zet de lijst op het klembord: frequentie (6 decimalen), kanaalnaam en AM, gescheiden door tabs – om in ARC260 of Excel te plakken':
      'Puts the list on the clipboard: frequency (6 decimals), channel name and AM, separated by tabs – to paste into ARC260 or Excel',
    'Begint een nieuwe lijst (de oude is weg)': 'Starts a new list (the old one is gone)',
    'Zoekt steeds opnieuw de hele luchtvaartband af (118–137 MHz, ± 10 s per ronde) en houdt per kanaal bij hoe vaak er iets te horen was. Laat het een avond lopen: ook kanalen die maar af en toe praten komen erin. Tijdens het verzamelen hoor je niets. De lijst blijft bewaard, ook na afsluiten. ·':
      'Searches the whole airband (118–137 MHz, ± 10 s per round) over and over and keeps track per channel of how often something was heard. Leave it running for an evening: channels that only talk now and then get in too. You hear nothing while collecting. The list is kept, also after closing. ·',
    '= de echte frequentie, zo in de scanner (ARC260) zetten ·': '= the real frequency, enter it like this in the scanner (ARC260) ·',
    '= wat in de frequentielijsten staat ·': '= what the frequency lists say ·',
    '= oud 25 kHz-kanaal met verschoven draaggolf ·': '= old 25 kHz channel with an offset carrier ·',
    '= in bijna elke ronde: ATIS/VOLMET, of een stoorpiekje van de dongle (even luisteren) · Klik op een regel om te luisteren (verzamelen stopt dan).':
      '= in almost every round: ATIS/VOLMET, or a spur of the dongle (have a listen) · Click a line to listen (collecting then stops).',
  };

  // patronen voor teksten met getallen of namen erin ({} = wordt zelf ook vertaald)
  const P = [
    ['LUCHTVAART {}', 'AIRBAND {}'],
    ['Lopende zendernaam: {}', 'Scrolling station name: {}'],
    ['{} OFFSET', '{} OFFSET'],
    ['Waarschijnlijk 25 kHz-kanaal {} met verschoven draaggolf (offset, {} kHz): meerdere zenders net naast elkaar · in de scanner {} zetten', 'Probably 25 kHz channel {} with an offset carrier ({} kHz): several transmitters just apart · enter {} in the scanner'],
    ['{} kanalen gevonden in {} rondes (sinds {})', '{} channels found in {} rounds (since {})'],
    ['{} kanalen gevonden in {} rondes (sinds {}) · gestopt', '{} channels found in {} rounds (since {}) · stopped'],
    ['{} kanalen gevonden in {} rondes', '{} channels found in {} rounds'],
    ['{} kanalen gevonden in {} rondes · gestopt', '{} channels found in {} rounds · stopped'],
    ['Opgeslagen: {}', 'Saved: {}'],
    ['Gekopieerd: {} regels (frequentie · kanaalnaam · AM) – plak ze in ARC260 of Excel met Ctrl+V', 'Copied: {} lines (frequency · channel name · AM) – paste them into ARC260 or Excel with Ctrl+V'],
    ['kanaal {}', 'channel {}'],
    ['Kanaalnaam {} · oud 25 kHz-kanaal {} · echte frequentie {} MHz (zo in de scanner zetten)', 'Channel name {} · old 25 kHz channel {} · real frequency {} MHz (enter this in the scanner)'],
    ['Kanaalnaam {} · echte frequentie {} MHz (zo in de scanner zetten)', 'Channel name {} · real frequency {} MHz (enter this in the scanner)'],
    ['Noise blanker: {}% van het signaal weggeknipt', 'Noise blanker: {}% of the signal cut out'],
    ['Overgeslagen: {} deze sessie, {} altijd', 'Skipped: {} this session, {} always'],
    ['Herkend: {}', 'Detected: {}'],
    ['CB KANAAL {}', 'CB CHANNEL {}'], ['MARIFOON KANAAL {} WAL', 'MARINE CHANNEL {} SHORE'], ['MARIFOON KANAAL {}', 'MARINE CHANNEL {}'], ['SCHEEPVAART · SPRAAK {}', 'MARITIME HF · VOICE {}'], ['SCHEEPVAART · {}', 'MARITIME HF · {}'],
    ['PMR KANAAL {}', 'PMR CHANNEL {}'], ['LPD KANAAL {}', 'LPD CHANNEL {}'],
    ['{} vermelding(en) op deze frequentie (± 1 kHz) · nu {} UTC ({}) · ● = volgens het schema nu in de lucht, – = geen uitzendtijden bekend', '{} listing(s) on this frequency (± 1 kHz) · now {} UTC ({}) · ● = on air now according to the schedule, – = no broadcast times known'],
    ['{} vermelding(en) op deze frequentie (± 1 kHz) · nu {} UTC ({}) · ● = volgens het schema nu in de lucht, – = geen uitzendtijden bekend · {} niet nu (knop OOK NIET NU)', '{} listing(s) on this frequency (± 1 kHz) · now {} UTC ({}) · ● = on air now according to the schedule, – = no broadcast times known · {} not now (button ALSO NOT NOW)'],
    ['Rotor naar {}° ({})', 'Rotator to {}° ({})'],
    ['+{} zenders', '+{} transmitters'], ['− zenders', '− transmitters'],
    ['{} – zendmast {} (bron: Ofcom, Contains Ofcom data)', '{} – transmitter {} (source: Ofcom, Contains Ofcom data)'],
    ['{} – zendmast {} (bron: maps.fmdx.org)', '{} – transmitter {} (source: maps.fmdx.org)'],
    ['· {} mogelijke masten, de waarschijnlijkste getoond', '· {} possible sites, the most likely one shown'],
    ['Op deze frequentie heb je {} verschillende zenders gelogd – het display wisselt ertussen (?: welke er nu uitzendt weet het programma niet):', 'You have logged {} different stations on this frequency – the display alternates between them (?: the program does not know which one is on air now):'],
    ['Uit je DX-logboek: gelogd op {}', 'From your DX log: logged on {}'],
    ['Opname loopt… nog {} s – niet verstemmen', 'Recording… {} s to go – do not retune'],
    ['"{}" opzoeken op de kaart (OpenStreetMap) …', 'Looking up "{}" on the map (OpenStreetMap) …'],
    ['Gevonden: {}', 'Found: {}'],
    ['Wijziging opgeslagen: {}', 'Change saved: {}'],
    ['Opgeslagen in dxlog\\{}', 'Saved in dxlog\\{}'],
    ['Gekopieerd: {} – in Excel op de eerste lege rij plakken met Ctrl+V.', 'Copied: {} – paste in Excel on the first empty row with Ctrl+V.'],
    ['Gekopieerd als tekst: {} – plakken in WhatsApp of Facebook.', 'Copied as text: {} – paste in WhatsApp or Facebook.'],
    ['Je past de regel aan van {}. Verander wat nodig is en klik op WIJZIGING OPSLAAN (of ANNULEREN).', 'You are editing the line of {}. Change what is needed and click SAVE CHANGE (or CANCEL).'],
    ['Verwijderd: {} (staat nog in dxlog\\verwijderd.csv, voor het geval dat).', 'Deleted: {} (still kept in dxlog\\verwijderd.csv, just in case).'],
    ['{} plaatsen ingelezen uit {}.', '{} places read from {}.'],
    ['{} regels zonder richting of afstand overgeslagen.', '{} lines without bearing or distance skipped.'],
    ['Verschillende waarden bij: {} (de meest gebruikte is genomen).', 'Different values for: {} (the most used one was taken).'],
    ['Bezig met scannen… {}%', 'Scanning… {}%'],
    ['{} stations gevonden (scan van {})', '{} stations found (scan of {})'],
    ['Nog geen geheugens{}. Stem af op een zender, typ een naam en klik OPSLAAN.', 'No memories yet{}. Tune to a station, type a name and click SAVE.'],
    ['Verre zender: {} · {} · {} km', 'Distant station: {} · {} · {} km'],
    ['Tropo nu: {}', 'Tropo now: {}'],
    ['komende 24 uur: {}', 'next 24 hours: {}'],
    ['TROPO! Je ontvangt {} uit {} ({}) op {} km · richting {} · {} MHz', 'TROPO! You are receiving {} from {} ({}) at {} km · bearing {} · {} MHz'],
    ['Tropo verwacht: {} {} van {} tot {} uur – kijk op FM en 3,5m!', 'Tropo expected: {} {} from {} to {} – check FM and 3.5m!'],
    ['ROT ZOEKT {}', 'ROT SEARCH {}'],
    ['Noord ijken… stap {} van {} (naar {}) · {} metingen – niet afstemmen', 'North calibration… step {} of {} (to {}) · {} measurements – do not tune'],
    ['Zoeken… stap {} van {} (naar {}) · {} metingen – niet afstemmen', 'Searching… step {} of {} (to {}) · {} measurements – do not tune'],
    ['Draait naar {}…', 'Turning to {}…'],
    ['Verbonden ({}) · stand {}', 'Connected ({}) · position {}'],
    ['DRAAI NAAR ZENDER ({}°, gemeten)', 'TURN TO STATION ({}°, measured)'],
    ['DRAAI NAAR ZENDER ({})', 'TURN TO STATION ({})'],
    ['Draait naar de beste richting die ZOEK BESTE RICHTING voor deze zender heeft gemeten ({}); de richting naar de zender zelf is {}°', 'Turns to the best bearing that FIND BEST BEARING measured for this station ({}); the bearing to the station itself is {}°'],
    ['Draait naar de beste richting die ZOEK BESTE RICHTING voor deze zender heeft gemeten ({})', 'Turns to the best bearing that FIND BEST BEARING measured for this station ({})'],
    ['Beste richting: {} · onthouden voor DRAAI NAAR ZENDER', 'Best bearing: {} · remembered for TURN TO STATION'],
    ['Beste richting: {} · verschil te klein, niet onthouden', 'Best bearing: {} · difference too small, not remembered'],
    ['NOORD IJKEN OP DEZE ZENDER ({})', 'NORTH CALIBRATION ON THIS STATION ({})'],
    ['({}) · sterkst: {} ({}) · verschil {} dB', '({}) · strongest: {} ({}) · difference {} dB'],
    ['(S/N {}) · slechtste: {} (S/N {}) · verschil {} dB', '(S/N {}) · worst: {} (S/N {}) · difference {} dB'],
    ['Noord geijkt op een zender op {}: {} gevonden.', 'North calibrated on a station at {}: {} found.'],
    ['(was {}, verschil {}).', '(was {}, difference {}).'],
    ['{} – {} · {} breed{}', '{} – {} · {} wide{}'],
    ['Gemeten over de laatste 30 seconden: {}. Je mag het cijfer aanpassen.', 'Measured over the last 30 seconds: {}. You may change the figure.'],
    ['Nog niets gelogd in {}', 'Nothing logged yet in {}'],
    ['Laatste regels uit {}', 'Latest lines from {}'],
    ['ALLEEN {}', 'ONLY {}'],
    ['KOPIEER NIEUWE REGELS {}', 'COPY NEW LINES {}'],
    ['EasyDX ontvangst, versie {} aangepast', 'EasyDX reception, version {} modified'],
    ['v{} aangepast', 'v{} modified'],
    ['EasyDX software, versie {} aangepast', 'EasyDX software, version {} modified'],
    ['EasyDX ontvangst, versie {}', 'EasyDX reception, version {}'],
    ['{} zenders op deze frequentie{}', '{} stations on this frequency{}'],
    ['Misschien: {}', 'Maybe: {}'],
    ['zwaai {} kHz · pilot {} kHz · RDS {} kHz', 'deviation {} kHz · pilot {} kHz · RDS {} kHz'],
    ['zwaai {} kHz · pilot {} kHz · RDS {} kHz · zwak signaal: ruis telt mee', 'deviation {} kHz · pilot {} kHz · RDS {} kHz · weak signal: noise counts'],
    ['KOPIEER ALLES {}', 'COPY ALL {}'],
    ['fading {} dB (S/N in de dips {} dB)', 'fading {} dB (S/N in the dips {} dB)'],
    ['{} · niet in logboek', '{} · not in log'],
    ['RDS zegt {}. Op deze frequentie heb je gelogd: {}', 'RDS says {}. Logged on this frequency: {}'],
    ['ALLES VAN {} KOPIËREN? NOG EEN KLIK', 'COPY ALL OF {}? CLICK AGAIN'],
    ['Nog niets gelogd in {}.', 'Nothing logged in {} yet.'],
    ['Alle {} regels van {} gekopieerd (oudste eerst). In je EasyDX-Excel-logboek: tabblad {} → alles onder de kopregel weghalen → in de eerste lege cel onder "Datum" klikken → Ctrl+V.', 'All {} lines of {} copied (oldest first). In your EasyDX Excel log: sheet {} → remove everything below the header row → click the first empty cell under "Datum" → Ctrl+V.'],
    ['{} regel(s) zonder richting aangevuld uit bekende plaatsen (reservekopie in de map dxlog).', '{} line(s) without a bearing completed from known places (backup in the dxlog folder).'],
    ['{} regel(s): richting verbeterd naar de grootcirkel (de echte richting voor de antenne; reservekopie in de map dxlog).', '{} line(s): bearing corrected to the great circle (the real direction for the antenna; backup in the dxlog folder).'],
    ['{} regel(s) zonder richting aangevuld uit bekende plaatsen (reservekopie in de map dxlog). {} regel(s): richting verbeterd naar de grootcirkel (de echte richting voor de antenne; reservekopie in de map dxlog).', '{} line(s) without a bearing completed from known places. {} line(s): bearing corrected to the great circle (the real direction for the antenna; backup in the dxlog folder).'],
    ['Regels uit {} · klik op een kolomkop om te sorteren', 'Entries from {} · click a column header to sort'],
    ['Regels uit alle banden · klik op een kolomkop om te sorteren', 'Entries from all bands · click a column header to sort'],
    ['Klik = sorteren op {} (nog een keer klikken = andersom)', 'Click = sort by {} (click again = reverse)'],
    ['"{}" opzoeken in de zendmastlijst …', 'Looking up "{}" in the transmitter list …'],
    ['⚠ Gevonden: {} · {} · {} km – dat is ver voor FM; klopt de plaats?', '⚠ Found: {} · {} · {} km – that is far for FM; is the place right?'],
    ['⚠ Gevonden: {} · {} · {} km – er zijn meer plaatsen met deze naam; klopt dit niet, typ er de provincie of een plaats in de buurt achter (bijv. "Noordwolde Friesland").', '⚠ Found: {} · {} · {} km – there are several places with this name; if this is wrong, add the province or a nearby town (e.g. "Noordwolde Friesland").'],
    ['⚠ Gevonden: {} · {} · {} km – er zijn meer plaatsen met deze naam; klopt dit niet, typ er de provincie of een plaats in de buurt achter (bijv. "Noordwolde Friesland"). – dat is ver voor FM; klopt de plaats?', '⚠ Found: {} · {} · {} km – there are several places with this name; if this is wrong, add the province or a nearby town. – that is far for FM; is the place right?'],
    ['Rotor staat op {}°: deze zender past daar het best bij ({}° ernaast, de volgende {}°) – het display wisselt nu niet.', 'Rotator is at {}°: this station fits best ({}° off, the next one {}°) – the display no longer alternates.'],
    ['Past bij de rotorstand: {}', 'Matches the rotator position: {}'],
    ['{} graden', '{} degrees'],
    ['Frequentie {}', 'Frequency {}'],
    ['Volume {}', 'Volume {}'],
    ['Band: {}', 'Band: {}'], ['Mode: {}', 'Mode: {}'], ['Filter: {}', 'Filter: {}'], ['Stap: {}', 'Step: {}'],
    ['{} min', '{} min'],
    ['Bezig met inlezen van {}', 'Reading {}'],
    ['Verbinden met {}', 'Connecting to {}'],
    ['Haperingen: {}', 'Dropouts: {}'],
    ['haperingen: {}', 'dropouts: {}'],
    ['geluid {}', 'audio {}'], ['blokken {}', 'blocks {}'],
    ['Video-opname loopt {}', 'Video recording {}'],
    ['{} zenders op deze frequentie, welke nu uitzendt is onbekend', '{} stations on this frequency, which one is on air now is unknown'],
    ['• {} · gelogd {}', '• {} · logged {}'],
    ['{}, aan', '{}, on'], ['{}, uit', '{}, off'], ['richting {} graden', 'bearing {} degrees'],
    ['{} kilometer', '{} kilometres'],
    ['{}. Kieslijst: Enter of {}', '{}. List: Enter or {}'],
    ['FILTER kiezen ({})', 'Choose FILTER ({})'],
    ['Nog niets gelogd in {}.', 'Nothing logged yet in {}.'],
    ['Leesfout van de dongle (code {}) – USB-kabel losgeraakt?', 'Read error from the dongle (code {}) – USB cable loose?'],
    ['Geen geluid: {}', 'No audio: {}'],
    ['SINPO gemeten: {}', 'SINPO measured: {}'], ['buur {}', 'neighbour {}'],
    ['In gebruik: {}', 'In use: {}'],
    ['Gekozen: {}. Klik op OPSLAAN.', 'Selected: {}. Click SAVE.'], ['coördinaten {}', 'coordinates {}'],
    ['Kalibreren: afwijking te groot ({}) – staat de zender op de juiste frequentie?', 'Calibrate: offset too large ({}) – is the station on the correct frequency?'],
    ['Frequentiecorrectie dongle: {} (was {})', 'Dongle frequency correction: {} (was {})'],
    ['Opgeslagen: opnames\\{}', 'Saved: opnames\\{}'],
    ['IQ-opname mislukt: {}', 'IQ recording failed: {}'],
    ['Frequentie {} MHz niet haalbaar met deze dongle (code {})', 'Frequency {} MHz not possible with this dongle (code {})'],
    ['Opslaan mislukt: {}', 'Saving failed: {}'], ['Opslaan lukt niet ({}).', 'Saving failed ({}).'],
    ['Opzoeken lukt niet ({}). Geen internet? Typ dan de coördinaten, bijv. 52.37, 4.90', 'Lookup failed ({}). No internet? Then type the coordinates, e.g. 52.37, 4.90'],
    ['"{}" niet gevonden op de kaart. Vul richting en afstand zelf in.', '"{}" not found on the map. Fill in bearing and distance yourself.'],
    ['Poort {} is bezet (antwoorden van PstRotator): {}', 'Port {} is in use (answers from PstRotator): {}'],
    ['Geen verbinding met rotctld op {} ({})', 'No connection with rotctld at {} ({})'],
    ['rotctld meldt fout ({})', 'rotctld reports an error ({})'],
    ['{} kan niet geopend worden – juiste COM-poort, en geen ander rotorprogramma open? ({})', '{} cannot be opened – correct COM port, and no other rotator program open? ({})'],
    ['Zoeken afgebroken: {}', 'Search aborted: {}'],
    ['Geen plaatsen gevonden. {}', 'No places found. {}'],
    ['Tropo-verwachting niet opgehaald ({}); probeert het straks opnieuw.', 'Tropo forecast not fetched ({}); will try again later.'],
  ].map(([nl, en]) => {
    const esc = nl.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\}/g, '(.+?)');
    return [new RegExp('^' + esc + '$', 's'), en];
  });

  // vertaal één tekst
  const cache = new Map();
  function tr(s) {
    if (typeof s !== 'string' || !s || !/[A-Za-zÀ-ÿ]/.test(s)) return s;
    if (cache.has(s)) return cache.get(s);
    const r = trNieuw(s);
    if (cache.size > 5000) cache.clear();
    cache.set(s, r);
    return r;
  }
  function trNieuw(s) {
    const m = s.match(/^(\s*)([\s\S]*?)(\s*)$/);
    const voor = m[1], kern = m[2], na = m[3];
    if (!kern) return s;
    return voor + trKern(kern) + na;
  }
  function trKern(k) {
    if (Object.prototype.hasOwnProperty.call(W, k)) return W[k];
    const lp = k.match(/^([\s\S]*?\S)([.!?:;,])$/);
    if (lp && Object.prototype.hasOwnProperty.call(W, lp[1])) return W[lp[1]] + lp[2];
    if (k.includes('\n')) return k.split('\n').map(tr).join('\n');
    // lichtkrant: dezelfde tekst twee keer met een bolletje ertussen
    const bol = k.match(/^([\s\S]+?)(\s+•\s+)([\s\S]+)$/);
    if (bol) return trKern(bol[1]) + bol[2] + trKern(bol[3]);
    for (const [re, en] of P) {
      const g = k.match(re);
      if (g) { let i = 1; return en.replace(/\{\}/g, () => trKern(g[i++] || '')); }
    }
    if (k.includes(', ') && k.length < 240) {
      const delen = k.split(', ');
      const nw = delen.map(d => trKern(d));
      if (nw.some((d, i) => d !== delen[i])) return nw.join(', ');
    }
    if (k.includes(' · ')) {
      const delen = k.split(' · ');
      const nw = delen.map(d => trKern(d));
      if (nw.some((d, i) => d !== delen[i])) return nw.join(' · ');
    }
    // losse woorden in korte statusregels (bijv. "BW AUTO 84 kHz", "SQL OPEN", "ROT 235°")
    const losse = { 'DICHT': 'CLOSED', 'OPEN': 'OPEN', 'ZWAK': 'WEAK', 'ZOEKT': 'SEARCH', 'gemeten': 'measured',
      'zonder': 'without', 'kort gemeten': 'measured briefly' };
    // "Label: waarde" (o.a. de voorleeslijst voor NVDA)
    const lw = k.match(/^([^:]{2,24}): (.+)$/s);
    if (lw && Object.prototype.hasOwnProperty.call(W, lw[1])) return W[lw[1]] + ': ' + trKern(lw[2]);
    // korte statusregels met losse hoofdletterwoorden (bijv. "STAP 9 kHz", "SQL DICHT", "BW AUTO 84 kHz")
    if (k.length < 40 && /[A-Z]{2}/.test(k)) {
      const ws = k.split(' ');
      const nw = ws.map(w => (/^[A-Z][A-Z\-]+:?$/.test(w) ? (losse[w] || (Object.prototype.hasOwnProperty.call(W, w) ? W[w] : w)) : w));
      if (nw.some((w, i) => w !== ws[i])) return nw.join(' ');
    }
    return k;
  }
  window.T = tr;

  // ---------------------------------------------------------------- DOM-schrijven onderscheppen
  const SLA_OVER = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'INPUT']);
  function vertaalBoom(root) {
    if (!root) return;
    if (root.nodeType === 3) {
      const p = root.parentNode;
      if (p && SLA_OVER.has(p.nodeName)) return;
      const n = tr(root.nodeValue);
      if (n !== root.nodeValue) root.nodeValue = n;
      return;
    }
    if (root.nodeType !== 1 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (SLA_OVER.has(root.nodeName) && root.nodeName !== 'INPUT') return;
      for (const a of ['title', 'aria-label', 'placeholder', 'alt']) {
        if (root.hasAttribute && root.hasAttribute(a)) {
          const v = origGetAttr.call(root, a), n = tr(v);
          if (n !== v) origSetAttr.call(root, a, n);
        }
      }
      if (root.nodeName === 'INPUT') return;
    }
    for (const c of Array.from(root.childNodes)) vertaalBoom(c);
  }

  const Np = Node.prototype, Ep = Element.prototype, Hp = HTMLElement.prototype;
  const tcD = Object.getOwnPropertyDescriptor(Np, 'textContent');
  const ihD = Object.getOwnPropertyDescriptor(Ep, 'innerHTML');
  const tiD = Object.getOwnPropertyDescriptor(Hp, 'title');
  const phD = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'placeholder');
  const origSetAttr = Ep.setAttribute, origGetAttr = Ep.getAttribute;
  const ORIG = new WeakMap();   // element → {soort: [origineel, vertaald]}
  const bewaar = (el, soort, o, v) => { let r = ORIG.get(el); if (!r) ORIG.set(el, r = {}); r[soort] = [o, v]; };
  const terug = (el, soort, huidig) => { const r = ORIG.get(el); return r && r[soort] && r[soort][1] === huidig ? r[soort][0] : huidig; };

  Object.defineProperty(Np, 'textContent', {
    configurable: true,
    get() { return terug(this, 't', tcD.get.call(this)); },
    set(v) {
      if (this.nodeType === 1 && SLA_OVER.has(this.nodeName)) return tcD.set.call(this, v);
      const s = v == null ? '' : String(v), n = tr(s);
      tcD.set.call(this, n);
      if (n !== s) bewaar(this, 't', s, tcD.get.call(this));
    },
  });
  Object.defineProperty(Ep, 'innerHTML', {
    configurable: true,
    get() { return terug(this, 'h', ihD.get.call(this)); },
    set(v) {
      const s = v == null ? '' : String(v);
      ihD.set.call(this, s);
      if (SLA_OVER.has(this.nodeName)) return;
      vertaalBoom(this);
      const n = ihD.get.call(this);
      if (n !== s) bewaar(this, 'h', s, n);
    },
  });
  Object.defineProperty(Hp, 'title', {
    configurable: true,
    get() { return terug(this, 'ti', tiD.get.call(this)); },
    set(v) { const s = v == null ? '' : String(v), n = tr(s); tiD.set.call(this, n); if (n !== s) bewaar(this, 'ti', s, n); },
  });
  Object.defineProperty(HTMLInputElement.prototype, 'placeholder', {
    configurable: true,
    get() { return phD.get.call(this); },
    set(v) { phD.set.call(this, tr(String(v))); },
  });
  Ep.setAttribute = function (a, v) {
    if (a === 'title' || a === 'aria-label' || a === 'placeholder' || a === 'alt') {
      const s = String(v), n = tr(s);
      origSetAttr.call(this, a, n);
      if (n !== s) bewaar(this, 'a:' + a, s, n);
      return;
    }
    return origSetAttr.call(this, a, v);
  };
  Ep.getAttribute = function (a) {
    const v = origGetAttr.call(this, a);
    return (a === 'title' || a === 'aria-label' || a === 'placeholder' || a === 'alt') && v != null ? terug(this, 'a:' + a, v) : v;
  };
  // ook tekst die met createTextNode / append wordt toegevoegd
  const origCTN = Document.prototype.createTextNode;
  Document.prototype.createTextNode = function (s) { return origCTN.call(this, tr(String(s))); };
  // document.title
  const dtD = Object.getOwnPropertyDescriptor(Document.prototype, 'title');
  Object.defineProperty(Document.prototype, 'title', { configurable: true, get() { return dtD.get.call(this); }, set(v) { dtD.set.call(this, tr(String(v))); } });

  // vaste tekst in de pagina vertalen zodra hij er is
  document.addEventListener('DOMContentLoaded', () => vertaalBoom(document.body));
})();
