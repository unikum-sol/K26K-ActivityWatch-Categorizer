# <img src="assets/icon.png" width="48" align="center"> K26K ActivityWatch Categorizer

Automatically sorts **uncategorized** time in [ActivityWatch](https://github.com/ActivityWatch/activitywatch)
into categories. It looks at every program that still shows up as *Uncategorized*, finds out what it is
(local Windows info + internet), suggests a category, and writes the rules into ActivityWatch for you.

![Screenshot with demo data](assets/screenshot.png)

*Deutsche Anleitung weiter unten.*

Tested with ActivityWatch **v0.14** (aw-server, Windows). Also available for **macOS** (Apple Silicon) and
**Linux** (x86_64): there the window, the dialogs and the update function are tested automatically on every build,
but the tool has not yet been tried against a real ActivityWatch on those systems, and the local Windows info
(step 2 below) is Windows-only, so recognition relies on the internet lookups.

The interface is inspired by the book *Joyful: The Surprising Power of Ordinary Things to Create
Extraordinary Happiness* by **Ingrid Fetell Lee** and its ten "aesthetics of joy" (energy, abundance,
freedom, harmony, play, surprise, transcendence, magic, celebration, renewal): warm colors, round shapes,
a donut that fills up as your time finds a home, small check-mark sparkles and confetti when rules are
written. Animations follow the Windows setting "Show animations" and can be switched off in the app.
On macOS and Linux the dialogs open as small normal windows; the round floating cards and the dimmed
background are Windows-only.
This is an independent project, not affiliated with or endorsed by the author.

## Download

Get **`K26K-ActivityWatch-Categorizer.exe`** from the
[latest release](https://github.com/unikum-sol/K26K-ActivityWatch-Categorizer/releases/latest) and double-click it.
No Python needed. ActivityWatch must be running (http://localhost:5600).

- The .exe is not code-signed, so Windows SmartScreen may show "Windows protected your PC":
  click *More info* → *Run anyway*. Each release lists the SHA-256 checksum of the file.
- Settings, cache and backups are stored next to the .exe (portable). If that folder is not writable
  (e.g. `C:\Program Files`), they go to `%LOCALAPPDATA%\K26K-ActivityWatch-Categorizer`.
- `K26K-ActivityWatch-Categorizer.exe --auto` works like `python categorizer.py --auto` (see below).

**macOS (Apple Silicon):** download `K26K-ActivityWatch-Categorizer-macOS-arm64.zip`, unzip it and move the
app to *Applications*. It is not notarized by Apple, so the first start is blocked: open *System Settings →
Privacy & Security*, scroll down and click *Open Anyway* (or run
`xattr -dr com.apple.quarantine /Applications/K26K-ActivityWatch-Categorizer.app` once).
Settings, cache and backups go to `~/Library/Application Support/K26K-ActivityWatch-Categorizer`.
Command line: `/Applications/K26K-ActivityWatch-Categorizer.app/Contents/MacOS/K26K-ActivityWatch-Categorizer --auto`.

**Linux (x86_64, glibc 2.35 or newer, e.g. Ubuntu 22.04+, Debian 12+, Fedora 36+):**
```
tar xzf K26K-ActivityWatch-Categorizer-linux-x86_64.tar.gz
./K26K-ActivityWatch-Categorizer
```
Settings are stored next to the program, or in `~/.local/share/K26K-ActivityWatch-Categorizer` if that folder
is not writable.

Check a download: `sha256sum -c <file>.sha256` (Linux, Git Bash) or `shasum -a 256 -c <file>.sha256` (macOS).

## Updates

The app looks for new [releases](https://github.com/unikum-sol/K26K-ActivityWatch-Categorizer/releases) by itself and
can install them. Click **Updates** at the top right to look right away and to choose how often it looks: *At every
start*, *Every day*, *Every week* (default), *Every month* or *Never*. A green dot on the button means that the app looks
by itself, an empty ring means that it does not.

When there is a new version, the button turns into **Update 1.x.y** and a small message appears. The card behind it
shows what is new. **Update now** downloads the new version, checks it, puts it in place of the old one and restarts
the app.

- Nothing is replaced before the download has the size and SHA-256 that GitHub lists for the release and the new
  version has passed a test start on your computer. If something goes wrong, the version you have stays in place.
  The files are not code-signed, so you trust this GitHub project, just as with a download by hand.
- Settings, cached lookups and backups are kept. A list that has not been written yet is not.
- The app cannot replace itself when it runs from source (use `git pull`), when its folder is write-protected
  (e.g. `C:\Program Files`), or when there is no ready-made download for your system. It then points to the download page.
- Without a window: `K26K-ActivityWatch-Categorizer.exe --update` installs the newest release, for example as a scheduled
  task next to `--auto`. The result is added to `categorizer.log`.
- Versions up to 1.1.1 do not have this function yet: replace them once by hand.

## Start from source

Requirements: Python 3.9+ with Tkinter and a running ActivityWatch (http://localhost:5600).
On Linux, Tkinter may be a separate package (`sudo apt install python3-tk`, `sudo dnf install python3-tkinter`).

- Windows: double-click **`K26K-ActivityWatch-Categorizer.pyw`** (or `start.bat`) – opens the window.
  macOS / Linux: `python3 categorizer.py`.
- Click **Scan**. Every uncategorized program becomes a card with its time, the evidence and a suggested category.
  - The three dots show the confidence: ●●● high, ●●○ medium, ●○○ low, ○○○ nothing found.
  - High/medium cards are ticked automatically. Click the round check on a card (or press Space) to change that.
  - Select a card to see *why* it got its suggestion in the side panel. Pick another category there and
    click **Set** (or choose `➕ ...` for a new one, e.g. `Media > Games`).
  - **Ignore program** hides a program in future scans.
  - Keys: ↑ ↓ move, Space tick, Ctrl+A select all, Ctrl+Enter write, Esc back to the list
    (on a Mac also Cmd+A and Cmd+Return).
- Click **Write to ActivityWatch**. A backup of your categories is saved to `backups\` first.
  Reload the ActivityWatch web UI (F5).

**Safety check:** a rule always covers the whole program. If some of a program's windows are already
categorized by title rules (e.g. GitHub tabs in a browser), the new rule can take that time over, because
ActivityWatch picks the deepest matching category (later ones win ties). The tool simulates this before
writing: rows that would move more than 1 minute (or more than 5 %) of already categorized time are marked
with ⚠, are not ticked, and are never written by `--auto`. The confirmation dialog shows how much would move.

Language: English by default, switch to German at the top right (or `python categorizer.py --lang de`).

## How it recognizes programs

1. **Known programs** (browsers, Windows tools, Office, Discord, Steam, ...) and installers.
2. **Local Windows info**: install path (e.g. `...\Emulators\...` or `...\SomeGame\...`),
   product name and company of the exe (Windows MuiCache + running processes), window titles.
   The install path alone only ever gives *low* confidence (Steam, for example, also ships non-games).
3. **Internet** (free, no account): Wikidata, Wikipedia, DuckDuckGo and **GitHub** (repository
   description and topics – good for small tools that have no Wikipedia page) for the program/folder name.
   GitHub allows only 10 searches per minute without a login, so the first scan of many unknown programs
   can take a few minutes; results are cached. Optional: put a GitHub token (no permissions needed) into
   `config.json` as `"github_token"` or into the environment variable `GITHUB_TOKEN` to make it faster.
4. **Related programs**: `mygame-launcher.exe`, `MyGameWindow.exe` or `My Game Starter.exe` get the category of
   `mygame.exe` – also if `mygame.exe` was categorized in an earlier run. Only the full name plus a typical
   suffix (launcher, starter, window, setup, x64, ...) counts, so `GameBar.exe` does not inherit from `MyGame.exe`.

The rule added to a category is an exact match on the exe name, e.g. `^mygame[.]exe$`
(no backslashes on purpose – ActivityWatch's query engine does not unescape them).
Existing categories are reused when possible (e.g. "Games", "Gaming", "Spiele").

### Optional: Claude AI engine

More accurate for unknown programs (it searches the web itself). Costs a little API money.
Programs are sent in batches of 25; if one batch fails, only its programs are marked as failed and the
rest of the scan is kept.

```
pip install anthropic
ant auth login        # or set ANTHROPIC_API_KEY
```

Then choose **Engine: Claude AI** in the window. Model and effort are in `config.json`
(`claude_model`, `claude_effort`).

## Unattended runs

```
python categorizer.py --auto --dry-run   # only show what would be written
python categorizer.py --auto             # write rules with "high" confidence
```

Output is also appended to `categorizer.log`. For a daily run, create a task in the Windows Task Scheduler
that runs `start.bat --auto`. Set `"auto_min_confidence": "medium"` in `config.json` to be less strict.

## Build it yourself

```
python build.py        (Windows: or double-click build.bat;  macOS / Linux: python3 build.py)
```

This creates a separate build environment in `.build-venv` (your normal Python stays untouched),
installs the pinned versions from `requirements-build.txt` (PyInstaller, the `anthropic` package so the
Claude engine works in the built program, and `truststore`) and builds for the system you run it on, plus a
`.sha256` file:

| System | Result in `dist/` |
|---|---|
| Windows | `K26K-ActivityWatch-Categorizer.exe` (one file, no console window) |
| macOS | `K26K-ActivityWatch-Categorizer.app` and the zipped `K26K-ActivityWatch-Categorizer-macOS-<arch>.zip` |
| Linux | `K26K-ActivityWatch-Categorizer` (one file) and `K26K-ActivityWatch-Categorizer-linux-<arch>.tar.gz` |

PyInstaller cannot build for another system, so each one is built on that system. The GitHub workflow
[`.github/workflows/build.yml`](.github/workflows/build.yml) builds macOS (Apple Silicon) and Linux in the cloud,
tests the window, the dialogs and the update function, starts the built program and attaches the downloads to a
published release.
You can also start it by hand under *Actions → Build macOS and Linux → Run workflow*.
The icon is `assets\icon.ico`; it is drawn by `assets\make_icon.py`
(run `.build-venv\Scripts\python assets\make_icon.py` after changing it).

## Third-party libraries and services

**From source, the free Web engine uses only the Python standard library.** The window is built with
Tkinter/Tcl-Tk, which ships with Python. All drawing and animations are the project's own code; the
window uses the system font: *Segoe UI* on Windows, the system UI font on macOS and Linux.

| Library | Used for | License |
|---|---|---|
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | Optional Claude AI engine (`pip install anthropic`) | Apache-2.0 |
| [truststore](https://github.com/sethmlarson/truststore) | Only in the built macOS and Linux programs: HTTPS with the certificates of the system | MIT |
| [PyInstaller](https://pyinstaller.org) | Building the program (`build.py`); its bootloader is part of each download | GPL-2.0-or-later with bootloader exception |
| [Pillow](https://python-pillow.org) | Only building: `assets/make_icon.py` draws the app icon, and PyInstaller turns it into the macOS icon; the GUI test takes screenshots with it | MIT-CMU |

The released programs (Windows, macOS, Linux) contain the Python runtime (PSF license), Tcl/Tk (BSD-style), and the `anthropic` SDK
with its dependencies: httpx2, httpcore2, h11, anyio, sniffio, idna, pydantic, pydantic-core,
annotated-types, typing-inspection, typing-extensions, jiter, truststore, docstring-parser and
opentelemetry-api. These are under MIT, BSD-3-Clause, Apache-2.0 or PSF licenses, all compatible with GPL-3.0.

**Online services.** While a scan runs, the free lookups send search terms built from each program,
namely its product name, exe name, install folder name and the main part of a window title:

- [Wikidata](https://www.wikidata.org)
- [Wikipedia](https://www.wikipedia.org)
- [DuckDuckGo](https://duckduckgo.com) (instant answers)
- the [GitHub](https://github.com) search API
- the [Claude API](https://www.anthropic.com), only with the Claude engine. It also receives the window
  titles and local facts (install path, product name, company) of the uncategorized programs.

The update search asks the GitHub API for the latest release of this project and sends nothing about your programs.
Set it to *Never* and the app only does this when you ask it to.

ActivityWatch is reached locally through its REST API at `http://localhost:5600`.

## Files

| File | Purpose |
|---|---|
| `config.json` | settings (created on first start): days, min. minutes, engine, language, ignored programs, `concept_map`, `update_check` (`start`, `daily`, `weekly`, `monthly` or `never`) |
| `cache.json` | cached internet lookups |
| `backups\` | copy of your categories before every write (to undo, send one back to `POST /api/0/settings/classes`) |
| `categorizer.log` | log of `--auto` and `--update` runs |
| `K26K-ActivityWatch-Categorizer.update-…` | folder that exists only during an update; the new version deletes it |

`concept_map` forces a kind of program into a category, e.g. `{"games": ["Gaming"], "system": ["System"]}`.
Kinds: games, programming, ai, browser, office, im, email, video, music, streaming, image, social, remote, system.

**Tip:** close the categories page in the ActivityWatch web UI before writing. If it stays open and you
press *Save* there later, it can overwrite the new rules with its old copy.

---

# Deutsch

K26K ActivityWatch Categorizer sortiert **unkategorisierte** Zeit in ActivityWatch automatisch in Kategorien ein.
Getestet mit ActivityWatch **v0.14** (aw-server, Windows). Gibt es auch für **macOS** (Apple Silicon) und
**Linux** (x86_64): Fenster, Dialoge und die Update-Funktion werden dort bei jedem Build automatisch getestet, mit
einem echten ActivityWatch auf diesen Systemen ist das Tool aber noch nicht ausprobiert. Die lokalen Windows-Infos
fehlen dort, die Erkennung läuft dann über die Internet-Suche.

**Design:** Die Oberfläche orientiert sich am Buch *Joyful* von **Ingrid Fetell Lee** und ihren zehn
„Ästhetiken der Freude“ – warme Farben, runde Formen, ein Ring, der sich füllt, sobald deine Zeit ein Zuhause
findet, kleine Funken beim Anhaken und Konfetti beim Speichern. Die Animationen richten sich nach der
Windows-Einstellung „Animationen anzeigen“ und lassen sich in der App abschalten. Unabhängiges Projekt,
nicht mit der Autorin verbunden.

**Download:** `K26K-ActivityWatch-Categorizer.exe` aus dem
[neuesten Release](https://github.com/unikum-sol/K26K-ActivityWatch-Categorizer/releases/latest) laden und
doppelklicken – kein Python nötig. Die exe ist nicht signiert; falls Windows SmartScreen warnt:
*Weitere Informationen* → *Trotzdem ausführen*. Einstellungen liegen neben der exe.
Selbst bauen: `python build.py` (oder `build.bat`), auf macOS/Linux `python3 build.py`.

**macOS (Apple Silicon):** `…-macOS-arm64.zip` entpacken, App nach *Programme* ziehen. Sie ist nicht von Apple
beglaubigt: beim ersten Start *Systemeinstellungen → Datenschutz & Sicherheit → Trotzdem öffnen* klicken.
Einstellungen liegen in `~/Library/Application Support/K26K-ActivityWatch-Categorizer`.

**Linux (x86_64, ab glibc 2.35, z. B. Ubuntu 22.04+):** `tar xzf …-linux-x86_64.tar.gz` und
`./K26K-ActivityWatch-Categorizer` starten. Aus dem Quellcode: `python3 categorizer.py` (Tkinter ggf. mit
`sudo apt install python3-tk` nachinstallieren).

**Updates:** Die App sucht von selbst nach neuen Releases und kann sie installieren. Ein Klick auf **Updates** oben
rechts sucht sofort; dort stellst du auch ein, wie oft gesucht wird: *Bei jedem Start*, *Jeden Tag*, *Jede Woche*
(Standard), *Jeden Monat* oder *Nie*. Ein grüner Punkt auf dem Knopf heißt, dass die App von selbst sucht, ein leerer
Ring, dass sie es nicht tut. Gibt es eine neue Version, heißt der Knopf **Update 1.x.y**. **Jetzt aktualisieren**
lädt sie herunter, prüft sie, ersetzt damit die alte und startet die App neu.

- Ersetzt wird erst, wenn Größe und SHA-256 des Downloads zu den Angaben bei GitHub passen und die neue Version auf
  deinem Computer einen Probestart bestanden hat. Geht etwas schief, bleibt deine bisherige Version an ihrem Platz.
  Die Dateien sind nicht signiert: Du vertraust also diesem GitHub-Projekt, genau wie beim Download von Hand.
- Einstellungen, gespeicherte Suchergebnisse und Sicherungen bleiben erhalten, eine noch nicht gespeicherte Liste nicht.
- Aus dem Quellcode (dort `git pull`), in einem schreibgeschützten Ordner (z. B. `C:\Program Files`) oder ohne fertigen
  Download für dein System kann sich die App nicht selbst ersetzen. Sie führt dich dann zur Download-Seite.
- Ohne Fenster: `K26K-ActivityWatch-Categorizer.exe --update` installiert das neueste Release, zum Beispiel als geplante
  Aufgabe neben `--auto`. Das Ergebnis steht in `categorizer.log`.
- Versionen bis 1.1.1 können das noch nicht: Ersetze sie einmal von Hand.

**Benutzung**

1. Die exe oder `K26K-ActivityWatch-Categorizer.pyw` doppelklicken (oder `start.bat`). Sprache oben rechts auf *Deutsch* stellen.
2. **Suchen** klicken. Jedes Programm erscheint als Karte; die drei Punkte zeigen die Sicherheit
   (●●● sicher, ●●○ mittel, ●○○ unsicher, ○○○ nichts gefunden).
   Sichere und mittlere Vorschläge sind schon angehakt; per Klick auf den runden Haken (oder Leertaste) änderst du das.
3. Karte auswählen: rechts steht, *warum* es diesen Vorschlag gibt. Dort bei Bedarf eine andere Kategorie wählen
   und **Setzen** klicken (`➕ ...` = neue Kategorie, z. B. `Media > Games`).
4. **In ActivityWatch speichern** – vorher wird automatisch eine Sicherung in `backups\` angelegt.
   Danach die ActivityWatch-Weboberfläche neu laden (F5).

**Sicherheitsprüfung:** Eine Regel gilt immer für das ganze Programm und kann deshalb Zeit übernehmen, die
schon über Titel-Regeln einsortiert war. Das Tool rechnet das vor dem Speichern durch: Zeilen, die mehr als
1 Minute (oder mehr als 5 %) bereits kategorisierte Zeit verschieben würden, bekommen ein ⚠, werden nicht
angehakt und von `--auto` nie geschrieben.

**Erkennung:** bekannte Programme, Installationspfad/Produktname/Firma aus Windows, Fenstertitel,
Wikidata/Wikipedia/DuckDuckGo/GitHub (kostenlos; GitHub erlaubt ohne Anmeldung nur 10 Suchen pro Minute, optional schneller mit `github_token` in `config.json`) und verwandte Programme (`mygame-launcher.exe` → wie `mygame.exe`).
Optional genauer mit der Claude-KI (`pip install anthropic`, dann `ant auth login` oder `ANTHROPIC_API_KEY`).

**Automatisch:** `python categorizer.py --auto` schreibt nur sichere Vorschläge (`--dry-run` zeigt sie nur an).
Für täglich: Windows-Aufgabenplanung mit `start.bat --auto`.

**Externe Bibliotheken:**
- **Aus dem Quellcode:** Die kostenlose Web-Erkennung braucht nur die Python-Standardbibliothek; das Fenster
  ist Tkinter.
- **Optional:** `anthropic` (Apache-2.0) für die Claude-KI.
- **Nur zum Bauen:** PyInstaller (GPL-2.0+ mit Bootloader-Ausnahme) und, nur für das Icon, Pillow (MIT-CMU).
- **In der exe enthalten:** Python, Tcl/Tk sowie `anthropic` mit seinen Abhängigkeiten (MIT/BSD/Apache-Lizenzen).
- **Online-Dienste bei einer Suche:** Wikidata, Wikipedia, DuckDuckGo und die GitHub-Such-API. Sie bekommen
  Suchbegriffe aus dem Programm (Produktname, exe-Name, Ordnername und der Hauptteil eines Fenstertitels).
- **Nur mit der Claude-Erkennung:** die Claude-API. Sie bekommt zusätzlich Fenstertitel, Installationspfad,
  Produktname und Firma der unkategorisierten Programme.
- **Update-Suche:** fragt die GitHub-API nach dem neuesten Release dieses Projekts und sendet nichts über deine
  Programme. Bei *Nie* passiert das nur, wenn du es der App sagst.

Details stehen oben unter *Third-party libraries and services*.

**Tipp:** Die Kategorien-Seite in der ActivityWatch-Weboberfläche vor dem Speichern schließen, sonst kann
ein späteres Speichern dort die neuen Regeln überschreiben.

## License

GPL-3.0 – see [LICENSE](LICENSE).
