"""UI texts in English (default) and German."""

LANGUAGES = {"en": "English", "de": "Deutsch"}

TEXTS = {
    "en": {
        "title": "K26K ActivityWatch Categorizer",
        "days": "Days:",
        "min_minutes": "Min. minutes:",
        "engine": "Engine:",
        "engine_web": "Web (free)",
        "engine_claude": "Claude AI (API key)",
        "language": "Language:",
        "scan": "Scan",
        "col_apply": "Apply",
        "col_app": "Program",
        "col_time": "Time",
        "col_category": "Suggested category",
        "col_confidence": "Confidence",
        "col_reason": "Reason",
        "details": "Details",
        "category": "Category for selected:",
        "set_category": "Set",
        "toggle": "Toggle apply",
        "select_good": "Select high/medium",
        "select_none": "Select none",
        "ignore": "Ignore program",
        "apply": "Write to ActivityWatch",
        "conf_high": "high",
        "conf_medium": "medium",
        "conf_low": "low",
        "conf_none": "-",
        "ready": "Ready. Click 'Scan' to look for uncategorized time.",
        "connecting": "Connecting to ActivityWatch...",
        "reading_local": "Reading local program information...",
        "looking_up": "Looking up {i}/{n}: {app}",
        "asking_claude": "Asking Claude about {n} programs (this can take a minute)...",
        "scan_done": "{n} uncategorized programs found ({minutes} min). {k} selected.",
        "no_uncat": "Nothing uncategorized found. Everything is sorted!",
        "confirm_apply": "Write {n} rules into your ActivityWatch categories?\n\nA backup of the current categories is saved first.",
        "applied": "{n} rules written.\nBackup: {backup}\n\nReload the ActivityWatch web UI (F5) to see them.",
        "nothing_selected": "No rows are marked for applying.",
        "error": "Error",
        "aw_error": "Could not talk to ActivityWatch:\n{err}",
        "claude_missing": "Claude engine needs the 'anthropic' package and credentials.\n\n"
                          "pip install anthropic\nthen sign in with 'ant auth login' or set ANTHROPIC_API_KEY.\n\n"
                          "Falling back to the free web engine.",
        "new_category": "New category (use > for subcategories, e.g. Media > Games):",
        "new_category_title": "Category",
        "ignored": "'{app}' will be ignored in future scans.",
        "webui_hint": "Tip: close the 'Categories' settings page in the ActivityWatch web UI before writing, "
                      "otherwise saving there can overwrite the new rules.",
        "busy": "A scan is already running.",
        "simulating": "Checking the effect on your existing categories...",
        "simulation_failed": "Could not check the effect on existing categories",
        "claude_unavailable": "Claude engine not available (package 'anthropic' missing) - used the web engine.",
        "scan_warnings": "The scan finished with warnings:",
        "moves_warning": "would move {m} min of already categorized time",
        "moves_detail": "Warning: this rule would move {m} min that is already in another category. "
                        "Not ticked automatically.",
        "confirm_moves": "Note: {m} min that are already categorized would move to the new categories:",
    },
    "de": {
        "title": "K26K ActivityWatch Categorizer",
        "days": "Tage:",
        "min_minutes": "Min. Minuten:",
        "engine": "Methode:",
        "engine_web": "Web (kostenlos)",
        "engine_claude": "Claude KI (API-Schlüssel)",
        "language": "Sprache:",
        "scan": "Suchen",
        "col_apply": "Übernehmen",
        "col_app": "Programm",
        "col_time": "Zeit",
        "col_category": "Vorgeschlagene Kategorie",
        "col_confidence": "Sicherheit",
        "col_reason": "Grund",
        "details": "Details",
        "category": "Kategorie für Auswahl:",
        "set_category": "Setzen",
        "toggle": "Übernehmen an/aus",
        "select_good": "Hoch/Mittel auswählen",
        "select_none": "Nichts auswählen",
        "ignore": "Programm ignorieren",
        "apply": "In ActivityWatch speichern",
        "conf_high": "hoch",
        "conf_medium": "mittel",
        "conf_low": "niedrig",
        "conf_none": "-",
        "ready": "Bereit. Klicke auf 'Suchen', um unkategorisierte Zeit zu finden.",
        "connecting": "Verbinde mit ActivityWatch...",
        "reading_local": "Lese lokale Programminformationen...",
        "looking_up": "Suche {i}/{n}: {app}",
        "asking_claude": "Frage Claude nach {n} Programmen (kann eine Minute dauern)...",
        "scan_done": "{n} unkategorisierte Programme gefunden ({minutes} Min.). {k} ausgewählt.",
        "no_uncat": "Nichts Unkategorisiertes gefunden. Alles einsortiert!",
        "confirm_apply": "{n} Regeln in deine ActivityWatch-Kategorien schreiben?\n\nVorher wird eine Sicherung der aktuellen Kategorien gespeichert.",
        "applied": "{n} Regeln gespeichert.\nSicherung: {backup}\n\nLade die ActivityWatch-Weboberfläche neu (F5), um sie zu sehen.",
        "nothing_selected": "Keine Zeilen zum Übernehmen markiert.",
        "error": "Fehler",
        "aw_error": "Keine Verbindung zu ActivityWatch:\n{err}",
        "claude_missing": "Die Claude-Methode braucht das Paket 'anthropic' und Zugangsdaten.\n\n"
                          "pip install anthropic\ndann mit 'ant auth login' anmelden oder ANTHROPIC_API_KEY setzen.\n\n"
                          "Es wird die kostenlose Web-Methode verwendet.",
        "new_category": "Neue Kategorie (mit > für Unterkategorien, z. B. Media > Games):",
        "new_category_title": "Kategorie",
        "ignored": "'{app}' wird bei zukünftigen Suchen ignoriert.",
        "webui_hint": "Tipp: Schließe vor dem Speichern die Kategorien-Seite in der ActivityWatch-Weboberfläche, "
                      "sonst kann ein Speichern dort die neuen Regeln überschreiben.",
        "busy": "Es läuft bereits eine Suche.",
        "simulating": "Prüfe die Auswirkung auf deine bestehenden Kategorien...",
        "simulation_failed": "Konnte die Auswirkung auf bestehende Kategorien nicht prüfen",
        "claude_unavailable": "Claude-Methode nicht verfügbar (Paket 'anthropic' fehlt) - Web-Methode verwendet.",
        "scan_warnings": "Die Suche ist mit Warnungen fertig geworden:",
        "moves_warning": "würde {m} Min. bereits kategorisierte Zeit verschieben",
        "moves_detail": "Achtung: Diese Regel würde {m} Min. verschieben, die schon in einer anderen Kategorie "
                        "sind. Nicht automatisch angehakt.",
        "confirm_moves": "Hinweis: {m} Min., die schon kategorisiert sind, würden in die neuen Kategorien wandern:",
    },
}


class Translator:
    def __init__(self, lang="en"):
        self.lang = lang if lang in TEXTS else "en"

    def __call__(self, key, **kw):
        text = TEXTS[self.lang].get(key) or TEXTS["en"].get(key, key)
        return text.format(**kw) if kw else text
