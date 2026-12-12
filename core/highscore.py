from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_MAGIC = b'TCGHS\x01'
_DEFAULT_SALT = b'tcg-highscores-v1-salt\x9e\xa1\x14\x8f'
_DEFAULT_KEY = hashlib.sha256(_DEFAULT_SALT).digest()
DEFAULT_HIGHSCORE_PATH = Path(__file__).resolve().parent.parent / '.highscores.dat'


def _resolve_key(secret_key: bytes | None = None) -> bytes:
    return _DEFAULT_KEY if secret_key is None else secret_key


def _sanitize_name(name: str) -> str:
    return ' '.join(name.splitlines()).strip()


def _sanitize_stats(stats: Mapping[str, Any]) -> dict[str, int | float]:
    return {
        k: v
        for k, v in stats.items()
        if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    }


@dataclass(frozen=True)
class StatSpec:
    """Specification for a single trackable and sortable game statistic."""

    key: str
    label: str
    reverse: bool = False
    formatter: Callable[[Any], str] = str

    def format(self, value: Any) -> str:
        """Format a raw stat value for display."""
        return '-' if value is None else self.formatter(value)


@dataclass(frozen=True)
class HighscoreEntry:
    """A single recorded highscore entry for a game."""

    name: str
    stats: dict[str, int | float] = field(default_factory=dict)


def encode_payload(data: dict[str, Any], secret_key: bytes | None = None) -> bytes:
    """Compress and HMAC-sign highscore data into a binary blob."""
    key = _resolve_key(secret_key)
    raw = json.dumps(data, separators=(',', ':'), sort_keys=True).encode('utf-8')
    compressed = zlib.compress(raw, level=9)
    signature = hmac.new(key, compressed, hashlib.sha256).digest()
    return _MAGIC + signature + compressed


def decode_payload(blob: bytes, secret_key: bytes | None = None) -> dict[str, Any]:
    """Verify HMAC signature and decompress binary highscore blob."""
    key = _resolve_key(secret_key)
    header_len = len(_MAGIC) + 32
    if len(blob) < header_len or not blob.startswith(_MAGIC):
        raise ValueError('invalid highscore file header')
    signature = blob[len(_MAGIC) : header_len]
    compressed = blob[header_len:]
    expected = hmac.new(key, compressed, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError('highscore signature verification failed')
    try:
        raw = zlib.decompress(compressed)
    except zlib.error as exc:
        raise ValueError('corrupted highscore payload') from exc
    data = json.loads(raw.decode('utf-8'))
    if not isinstance(data, dict):
        raise ValueError('invalid highscore payload')
    return data


class HighscoreStore:
    """Tamper-resistant persistent storage for multi-game highscores."""

    def __init__(self, path: Path | str = DEFAULT_HIGHSCORE_PATH, secret_key: bytes | None = None):
        self.path = Path(path)
        self.secret_key = secret_key
        self._entries: dict[str, list[HighscoreEntry]] = {}
        self.load()

    def load(self) -> None:
        """Load entries from disk; reset to empty if missing or tampered."""
        self._entries = {}
        if not self.path.is_file():
            return
        try:
            raw_data = decode_payload(self.path.read_bytes(), secret_key=self.secret_key)
        except (OSError, ValueError):
            return

        for game_id, rows in raw_data.items():
            if not isinstance(game_id, str) or not isinstance(rows, list):
                continue
            parsed: list[HighscoreEntry] = []
            for row in rows:
                if not isinstance(row, dict) or 'name' not in row:
                    continue
                clean_name = _sanitize_name(str(row['name']))
                if not clean_name:
                    continue
                raw_stats = row.get('stats')
                stats = _sanitize_stats(raw_stats) if isinstance(raw_stats, dict) else {}
                parsed.append(HighscoreEntry(name=clean_name, stats=stats))
            if parsed:
                self._entries[game_id] = parsed

    def save(self) -> None:
        """Persist current highscore entries to disk in signed binary format."""
        payload = {
            game_id: [{'name': e.name, 'stats': e.stats} for e in entries] for game_id, entries in self._entries.items()
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f'.{self.path.name}.tmp')
        tmp_path.write_bytes(encode_payload(payload, secret_key=self.secret_key))
        os.replace(tmp_path, self.path)

    def add_entry(self, game_id: str, name: str, stats: Mapping[str, int | float]) -> HighscoreEntry | None:
        """Add a new highscore entry if name is non-empty and persist to disk."""
        clean_name = _sanitize_name(name)
        if not clean_name:
            return None
        entry = HighscoreEntry(name=clean_name, stats=_sanitize_stats(stats))
        self._entries.setdefault(game_id, []).append(entry)
        self.save()
        return entry

    def get_entries(
        self,
        game_id: str,
        stat_specs: Sequence[StatSpec] = (),
        sort_by: str | None = None,
        limit: int = 10,
    ) -> list[HighscoreEntry]:
        """Return entries for `game_id` sorted by the chosen stat column."""
        entries = list(self._entries.get(game_id, []))
        if not entries or not stat_specs:
            return entries[:limit]

        spec_map = {s.key: s for s in stat_specs}
        primary = spec_map.get(sort_by or '', stat_specs[0])
        ordered_specs = [primary, *(s for s in stat_specs if s.key != primary.key)]

        def _sort_key(entry: HighscoreEntry) -> tuple[Any, ...]:
            parts: list[Any] = []
            for spec in ordered_specs:
                val = entry.stats.get(spec.key)
                parts.append((1, 0) if val is None else (0, -val if spec.reverse else val))
            return tuple(parts)

        entries.sort(key=_sort_key)
        return entries[:limit]
