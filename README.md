# EasyDX

**Wideband SDR receiver for Windows and the RTL-SDR dongle – 0.15 MHz to 1.7 GHz.**
DX the way it should be: tune, listen, log.

![The EasyDX front panel](screenshot.jpg)

EasyDX looks like a real receiver, with knobs you simply turn. No endless menus: switch on and listen.
The panel runs in your browser; everything runs on your own PC. The program is available in **English and Dutch** (switch in the DONGLE window).

## Features

- **Medium wave to 70 cm:** MW, SW, the amateur bands, CB, FM, 3.5 m, airband, marine, 2 m, 70 cm and DAB+.
- **Clean reception:** synchronous AM (also single sideband), noise filters NB, NR and NOTCH, filters from 500 Hz to 16 kHz, automatic FM bandwidth.
- **FM DX:** RDS (station name, radio text, programme type) and the transmitter site with distance and bearing (maps.fmdx.org), deviation/pilot/RDS meter, tropo forecast.
- **Search:** band SCAN, channel SCANNER, waterfall.
- **DX log** with a measured SINPO, copy to Excel or WhatsApp; noise log; audio and video recording.
- **Rotator** control (PstRotator, Hamlib rotctld, GS-232).
- **Accessible:** works with the NVDA screen reader, with keyboard shortcuts.

## Download

**Download:** the ready-to-run Windows version is under [Releases](../../releases/latest) (EasyDX_Windows.zip). See **MANUAL.txt** (English) or **HANDLEIDING.txt** (Dutch).

## Run from source

1. Install Python 3 (64-bit) and tick "Add python.exe to PATH".
2. Put `rtlsdr.dll`, `msvcr100.dll` and `pthreadVC2.dll` from the x64 folder of the [RTL-SDR Blog driver](https://github.com/rtlsdrblog/rtl-sdr-blog/releases) into the `driver` folder.
3. Run `installeer.bat` (installs the Python packages), then `start.bat`. `demo.bat` runs without a dongle.

Build the Windows version yourself with `maak_publieke_versie.bat` (PyInstaller).

## Questions and ideas

Please use [Issues](../../issues) and mention your version number (shown small on the panel, next to the logo).

## Support

EasyDX is free. If you find it useful, you can [buy a coffee on Ko-fi](https://ko-fi.com/dxluisterpost). Entirely voluntary.

## License

EasyDX is free software under the **GNU General Public License, version 2 or (at your option) any later version** – see [LICENSE](LICENSE). It contains components by others under their own licenses (librtlsdr, faad2, DAB tables after welle.io) – see LICENSE.txt. Hobby project, no warranty.

Made by DX Luisterpost (a Dutch listening post), together with Claude (AI).

---

## Nederlands

**EasyDX** is een gratis ontvangstprogramma voor Windows en de RTL-SDR-dongle, van 0,15 MHz tot 1,7 GHz. Het ziet eruit als een echte ontvanger: draaien, luisteren, loggen. Het programma is er in het Nederlands en Engels.

- Kant-en-klare versie: staat onder [Releases](../../releases/latest) (EasyDX_Windows.zip). Lees **HANDLEIDING.txt**.
- Zelf uit de broncode draaien: zie **LEESMIJ.txt**.
- Vragen of ideeën: via [Issues](../../issues), met je versienummer.
- Een kopje koffie: [ko-fi.com/dxluisterpost](https://ko-fi.com/dxluisterpost) – helemaal vrijwillig.

Gemaakt door DX Luisterpost, samen met Claude (AI). Gratis, open source (GNU GPL), zonder garantie.

73!
