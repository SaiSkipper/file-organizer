"""Which folder a file belongs in, decided by its extension."""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".heic", ".tiff", ".ico", ".raw"],
    "Documents": [".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".ppt", ".pptx", ".epub"],
    "Spreadsheets": [".xls", ".xlsx", ".csv", ".ods", ".tsv"],
    "Audio": [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"],
    "Video": [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"],
    "Code": [".py", ".js", ".ts", ".html", ".css", ".json", ".xml", ".yml", ".yaml", ".java", ".c",
             ".cpp", ".cs", ".go", ".rs", ".php", ".sh", ".ps1", ".sql", ".ipynb"],
    "Installers": [".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".apk", ".iso"],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
}
OTHER = "Other"


def _normalize(extension: str) -> str:
    extension = extension.strip().lower()
    return extension if extension.startswith(".") else f".{extension}"


class Rules:
    """Maps file extensions to category (folder) names."""

    def __init__(self, categories: dict[str, list[str]] | None = None) -> None:
        self.categories = DEFAULT_CATEGORIES if categories is None else categories
        self._by_extension: dict[str, str] = {}
        for name, extensions in self.categories.items():
            for extension in extensions:
                self._by_extension[_normalize(extension)] = name  # later categories win

    def category_for(self, path: Path) -> str:
        return self._by_extension.get(path.suffix.lower(), OTHER)

    @classmethod
    def from_json(cls, path: Path) -> Rules:
        """Load custom categories from a JSON file and merge them over the defaults.

        Example file:  {"Books": [".epub", ".mobi"], "Design": [".psd", ".fig"]}
        """
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"{path.name} is not valid JSON: {error}") from None

        valid = isinstance(data, dict) and all(
            isinstance(name, str) and name.strip()
            and isinstance(exts, list) and all(isinstance(e, str) and e.strip() for e in exts)
            for name, exts in data.items()
        )
        if not valid:
            raise ValueError(f'{path.name} must look like {{"Folder name": [".ext1", ".ext2"]}}')

        merged = {name: list(exts) for name, exts in DEFAULT_CATEGORIES.items()}
        merged.update({name.strip(): exts for name, exts in data.items()})
        return cls(merged)
