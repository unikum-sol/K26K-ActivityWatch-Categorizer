"""Concepts (kinds of programs), their keywords and how they map to ActivityWatch categories."""

import re

# id -> default category path, leaf names that identify an existing user category, keywords (en+de)
CONCEPTS = {
    "games": {
        "default": ["Media", "Games"],
        "leaf_names": ["games", "gaming", "game", "spiele", "zocken"],
        "keywords": ["video game", "videospiel", "computerspiel", "pc game", "game", "games", "spiel",
                     "spiele", "gaming", "emulator", "emulatoren", "emulation", "game engine",
                     "game launcher", "steamapps", "steam", "epic games", "gog games", "mmorpg", "rpg",
                     "role-playing game", "first-person shooter", "shooter", "fps", "ms/frame",
                     "playstation", "nintendo", "xbox", "ps2", "ps3", "ps4", "ps5", "psp", "gamepad", "gamepads", "game controller", "joystick", "simulation game", "strategy game",
                     "life simulation", "rennspiel", "riot games", "ubisoft", "battle.net", "launcher"],
    },
    "programming": {
        "default": ["Work", "Programming"],
        "leaf_names": ["programming", "programmieren", "development", "entwicklung", "coding", "dev"],
        "keywords": ["integrated development environment", "ide", "source-code editor",
                     "source code editor", "code editor", "programming", "programmiersprache",
                     "compiler", "debugger", "version control", "git", "software development",
                     "softwareentwicklung", "entwicklungsumgebung", "terminal emulator",
                     "command-line interface", "command line", "kommandozeile", "shell", "powershell",
                     "toolchain", "visual studio", "python", "rust"],
    },
    "ai": {
        "default": ["Work", "AI"],
        "leaf_names": ["ai", "ki", "artificial intelligence"],
        "keywords": ["chatbot", "large language model", "language model", "sprachmodell",
                     "ai assistant", "ki-assistent", "artificial intelligence", "künstliche intelligenz",
                     "generative artificial intelligence", "generative ai", "llm", "claude", "chatgpt",
                     "copilot", "anthropic", "openai"],
    },
    "browser": {
        "default": ["Browser"],
        "leaf_names": ["browser", "web", "internet", "surfen"],
        "keywords": ["web browser", "webbrowser", "browser"],
    },
    "office": {
        "default": ["Work", "Office"],
        "leaf_names": ["office", "büro", "documents", "dokumente"],
        "keywords": ["word processor", "textverarbeitung", "textverarbeitungsprogramm", "spreadsheet",
                     "tabellenkalkulation", "office suite", "bürosoftware", "presentation program",
                     "text editor", "texteditor", "note-taking", "notizen", "pdf reader", "pdf",
                     "microsoft word", "microsoft excel", "powerpoint", "libreoffice", "editor"],
    },
    "im": {
        "default": ["Comms", "IM"],
        "leaf_names": ["im", "chat", "messenger", "messaging"],
        "keywords": ["instant messaging", "instant messenger", "messenger", "chat client", "voip",
                     "video conferencing", "videokonferenz", "team collaboration", "chat"],
    },
    "email": {
        "default": ["Comms", "Email"],
        "leaf_names": ["email", "e-mail", "mail"],
        "keywords": ["email client", "e-mail client", "e-mail-programm", "e-mail", "email", "mail client"],
    },
    "video": {
        "default": ["Media", "Video"],
        "leaf_names": ["video", "videos", "movies", "filme"],
        "keywords": ["media player", "video player", "mediaplayer", "video streaming",
                     "streaming service", "video-on-demand", "video"],
    },
    "music": {
        "default": ["Media", "Music"],
        "leaf_names": ["music", "musik", "audio"],
        "keywords": ["music streaming", "audio player", "music player", "musikstreaming", "musik", "music"],
    },
    "streaming": {
        "default": ["Media", "Streaming"],
        "leaf_names": ["streaming", "recording", "aufnahme"],
        "keywords": ["screencast", "screencasting", "live streaming", "broadcasting software",
                     "streaming software", "screen recording", "bildschirmaufnahme", "obs studio"],
    },
    "image": {
        "default": ["Work", "Image"],
        "leaf_names": ["image", "images", "bilder", "grafik", "graphics", "photo", "fotos"],
        "keywords": ["image editor", "raster graphics editor", "vector graphics editor",
                     "graphics editor", "bildbearbeitung", "bildbearbeitungsprogramm", "image viewer",
                     "bildbetrachter", "photo", "foto"],
    },
    "social": {
        "default": ["Media", "Social Media"],
        "leaf_names": ["social media", "social", "soziale medien"],
        "keywords": ["social network", "social media", "soziales netzwerk", "social networking service"],
    },
    "remote": {
        "default": ["System", "Remote"],
        "leaf_names": ["remote", "remote desktop", "fernwartung"],
        "keywords": ["remote desktop", "remote access", "remote administration", "fernwartung",
                     "fernwartungssoftware", "fernzugriff", "remote control software", "game stream host"],
    },
    "system": {
        "default": ["System"],
        "leaf_names": ["system", "windows", "utilities", "tools", "werkzeuge", "system tools"],
        "keywords": ["system monitor", "hardware monitor", "hardware monitoring", "benchmark",
                     "system information", "systeminformation", "hard disk", "hard drive", "festplatte",
                     "ssd", "s.m.a.r.t.", "disk", "file manager", "dateimanager", "file archiver",
                     "packprogramm", "archive manager", "antivirus", "firewall", "backup",
                     "datensicherung", "task manager", "utility", "dienstprogramm", "device driver",
                     "treiber", "overclocking", "sensors", "installer", "setup", "uninstaller",
                     "updater", "network monitor", "sysinternals", "desktop search", "windows shell",
                     "system tool", "systemprogramm", "monitoring"],
    },
}

# Words that appear everywhere and should count less
WEAK = {"video", "music", "musik", "chat", "editor", "game", "spiel", "photo", "foto", "disk",
        "setup", "shell", "browser", "email", "e-mail", "pdf", "steam", "python", "rust", "git",
        "monitoring", "utility", "backup", "ide", "launcher"}

_KW_RE = {}


def keyword_regex(kw: str):
    rx = _KW_RE.get(kw)
    if rx is None:
        rx = re.compile(r"(?<![a-z0-9äöüß])" + re.escape(kw) + r"(?![a-z0-9äöüß])")
        _KW_RE[kw] = rx
    return rx


def score_text(text: str, weight: float, scores: dict, hits: dict):
    text = (text or "").lower()
    if not text:
        return
    for cid, c in CONCEPTS.items():
        for kw in c["keywords"]:
            if keyword_regex(kw).search(text):
                w = 0.5 if kw in WEAK else 1.0 + 0.5 * kw.count(" ")
                scores[cid] = scores.get(cid, 0.0) + w * weight
                hits.setdefault(cid, []).append(kw)


# Well-known exe names -> concept (exact, lower case)
KNOWN_APPS = {
    # Windows itself
    **{exe: "system" for exe in [
        "explorer.exe", "searchapp.exe", "searchhost.exe", "searchui.exe", "startmenuexperiencehost.exe",
        "shellexperiencehost.exe", "applicationframehost.exe", "dwm.exe", "csrss.exe", "taskmgr.exe",
        "mmc.exe", "rundll32.exe", "pickerhost.exe", "openwith.exe", "easeofaccessdialog.exe",
        "werfault.exe", "lockapp.exe", "systemsettings.exe", "control.exe", "regedit.exe", "consent.exe",
        "msiexec.exe", "dllhost.exe", "sihost.exe", "textinputhost.exe", "credentialuibroker.exe",
        "winrar.exe", "7zfm.exe", "7zg.exe", "everything.exe", "cpuz.exe", "gpu-z.exe", "hwinfo64.exe",
        "crystaldiskinfo.exe", "diskinfo64.exe", "diskmarkx64.exe", "autoruns64.exe", "autoruns.exe",
        "procexp64.exe", "procmon64.exe", "glasswire.exe", "hdsentinel.exe", "veeam.endpoint.tray.exe",
        "resmon.exe", "perfmon.exe", "musnotifyicon.exe", "musnotification.exe",
        "systemsettingsadminflows.exe", "wuauclt.exe", "smartscreen.exe", "lockapp.exe"]},
    # terminals / dev
    **{exe: "programming" for exe in [
        "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
        "code.exe", "devenv.exe", "notepad++.exe", "pycharm64.exe", "idea64.exe", "rider64.exe",
        "clion64.exe", "webstorm64.exe", "sublime_text.exe", "git-bash.exe", "mintty.exe",
        "github desktop.exe", "githubdesktop.exe", "cursor.exe", "zed.exe", "rustup-init.exe",
        "vs_setup_bootstrapper.exe", "vs_installer.exe"]},
    **{exe: "office" for exe in [
        "notepad.exe", "winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "soffice.bin",
        "soffice.exe", "acrord32.exe", "acrobat.exe", "sumatrapdf.exe", "obsidian.exe", "notion.exe"]},
    **{exe: "browser" for exe in [
        "msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
        "iexplore.exe", "librewolf.exe", "waterfox.exe", "zen.exe"]},
    **{exe: "ai" for exe in ["claude.exe", "chatgpt.exe", "ollama app.exe", "lm studio.exe"]},
    **{exe: "im" for exe in [
        "discord.exe", "teams.exe", "ms-teams.exe", "slack.exe", "telegram.exe", "whatsapp.exe",
        "signal.exe", "skype.exe", "zoom.exe", "element.exe", "teamspeak.exe", "ts3client_win64.exe"]},
    **{exe: "email" for exe in ["outlook.exe", "olk.exe", "thunderbird.exe", "hxoutlook.exe"]},
    **{exe: "music" for exe in ["spotify.exe", "itunes.exe", "foobar2000.exe", "musicbee.exe", "deezer.exe"]},
    **{exe: "video" for exe in ["vlc.exe", "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "plex.exe",
                                "mpv.exe", "netflix.exe"]},
    **{exe: "streaming" for exe in ["obs64.exe", "obs32.exe", "streamlabs obs.exe"]},
    **{exe: "image" for exe in ["photos.exe", "mspaint.exe", "paintdotnet.exe", "xnviewmp.exe",
                                "irfanview.exe", "i_view64.exe", "photoshop.exe", "inkscape.exe"]},
    **{exe: "games" for exe in ["steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "galaxyclient.exe",
                                "battle.net.exe", "eadesktop.exe", "ubisoftconnect.exe", "playnite.desktopapp.exe",
                                "launchbox.exe", "bigbox.exe", "retroarch.exe"]},
    **{exe: "remote" for exe in ["teamviewer.exe", "anydesk.exe", "mstsc.exe", "rustdesk.exe", "sunshine.exe",
                                 "parsecd.exe", "moonlight.exe"]},
}

# Installers, uninstallers and updaters: also inside names like "GameInstaller", "Uninstall", "AutoUpdate"
INSTALLER_RE = re.compile(r"setup|install|unins\d|update|^_ins|\.tmp$|\._mp$", re.IGNORECASE)


def resolve_category(concept: str, classes, concept_map=None):
    """Find the user's category for a concept (existing if possible), as a list of names."""
    if concept_map and concept in concept_map:
        value = concept_map[concept]
        if isinstance(value, str):  # "Media > Games" instead of ["Media", "Games"]
            value = value.split(">")
        if isinstance(value, (list, tuple)):
            path = [str(v).strip() for v in value if str(v).strip()]
            if path:
                return path
    c = CONCEPTS[concept]
    default = tuple(c["default"])
    leafs = set(c["leaf_names"])
    matches = [x for x in classes if x.get("name") and
               (tuple(x["name"]) == default or x["name"][-1].lower() in leafs)]
    if matches:
        # prefer categories that already have rules (a parent created only as a container has none),
        # then the default path, then the shallowest
        matches.sort(key=lambda x: (x.get("rule", {}).get("type") != "regex",
                                    tuple(x["name"]) != default, len(x["name"])))
        return list(matches[0]["name"])
    return list(c["default"])
