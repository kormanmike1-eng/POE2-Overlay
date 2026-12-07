"""Pure helpers for Exile-UI-derived PoE2 campaign layout selection."""
from __future__ import annotations

import re
from pathlib import Path

# The game logs an internal area ID. It does NOT log the randomized layout.
AREA_PATTERN = re.compile(r'\bGenerating level \d+ area ["\x27]([^"\x27]+)["\x27]', re.I)


def logged_area(line: str) -> str | None:
    match = AREA_PATTERN.search(line)
    if match:
        return match.group(1).strip()
    entered = re.search(r"\bYou have entered (.+?)\.?\s*$", line, re.I)
    return entered.group(1).strip() if entered else None


def resolve_area(area: str, zones: dict) -> str | None:
    if area in zones:
        return area
    if area.startswith("c_") and area[2:] in zones:
        return area[2:]
    normalized = area.strip().lower()
    if normalized.startswith("c_"):
        normalized = normalized[2:]
    if normalized in zones:
        return normalized
    def clean(value):
        return re.sub(r"^the\s+", "", value.strip().lower())
    matches = [key for key, info in zones.items()
               if clean(info.get("name", "")) == clean(normalized)]
    return matches[0] if len(matches) == 1 else None


def choices(filenames: list[str], area: str, selected: tuple[str, ...] = ()) -> list[tuple[str, str | None]]:
    """One level of candidate layout images. Clicking may reveal sub-layouts."""
    prefix = area + " "
    output = {}
    for filename in filenames:
        if not filename.startswith(prefix) or not filename.lower().endswith(".jpg"):
            continue
        stem = filename[len(prefix):-4]
        parts = stem.split("_")
        if len(parts) <= len(selected) or tuple(parts[:len(selected)]) != selected:
            continue
        next_parts = selected + (parts[len(selected)],)
        candidate = area + " " + "_".join(next_parts) + ".jpg"
        output[parts[len(selected)]] = candidate if candidate in filenames else None
    return sorted(output.items(), key=lambda pair: (pair[0].startswith("x"), pair[0]))


class AreaLogWatcher:
    """Reads only newly appended Client.txt lines, also recovering latest zone at startup."""

    def __init__(self, read_limit: int = 1024 * 1024):
        self.read_limit = read_limit
        self.path = None
        self.offset = 0
        self.partial = b""

    def poll(self, logfile: Path | None) -> str | None:
        if logfile is None:
            self.path = None
            self.offset = 0
            self.partial = b""
            return None
        logfile = Path(logfile)
        try:
            size = logfile.stat().st_size
            changed = logfile != self.path
            if changed or size < self.offset:
                self.path = logfile
                self.offset = max(0, size - self.read_limit)
                self.partial = b""
                drop_first = self.offset > 0
            else:
                drop_first = False
                if size == self.offset:
                    return None
                if size - self.offset > self.read_limit:
                    self.offset = size - self.read_limit
                    self.partial = b""
                    drop_first = True
            with logfile.open("rb") as stream:
                stream.seek(self.offset)
                if drop_first:
                    stream.readline()
                data = stream.read(self.read_limit)
                self.offset = stream.tell()
            data = self.partial + data
            lines = data.split(b"\n")
            self.partial = lines.pop() if data and not data.endswith(b"\n") else b""
            latest = None
            for raw in lines:
                match = logged_area(raw.decode("utf-8", errors="replace"))
                if match:
                    latest = match
            return latest
        except (OSError, ValueError):
            return None
