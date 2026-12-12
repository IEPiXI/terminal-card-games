from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from prompt_toolkit.mouse_events import MouseButton, MouseEvent, MouseEventType
from termcolor import colored

from core.highscore import HighscoreStore, StatSpec
from core.utils import format_border, strip_ansi
from menu.base import ScreenItem, SelectableScreen, center_line, colorize_suits
from menu.main_menu import TCG_BANNER


@runtime_checkable
class HighscoreTab(Protocol):
    """Protocol for tab metadata required by HighscoreScreen."""

    id: str
    title: str
    stat_specs: Sequence[StatSpec]


@dataclass(frozen=True)
class HighscoreGameTab:
    """Metadata for a game's highscore table."""

    id: str
    title: str
    stat_specs: Sequence[StatSpec] = ()


class HighscoreScreen(SelectableScreen):
    """Highscore table screen reusing SelectableScreen navigation and mouse handling."""

    banner: str = TCG_BANNER
    title: str = '♥ ♦  H I G H S C O R E S  ♠ ♣'
    MAX_ROWS: int = 10

    hints: tuple[ScreenItem, ...] = (
        ScreenItem('Enter', 'Select'),
        ScreenItem('Esc', 'Back'),
        ScreenItem('q', 'Quit'),
    )

    def __init__(
        self,
        games: Sequence[HighscoreTab],
        store: HighscoreStore,
        on_close: Callable[[], None],
        on_quit: Callable[[], None] | None = None,
        initial_game_id: str | None = None,
    ) -> None:
        self.games = list(games)
        self.store = store
        self._on_close = on_close
        self.game_idx: int = (self._find_game_idx(initial_game_id) or 0) if initial_game_id else 0
        self.sort_idx: int = 0

        super().__init__(items=self._build_items(), on_select=self._handle_action, on_quit=on_quit)

        @self.kb.add('escape')
        @self.kb.add('h')
        @self.kb.add('H')
        def _(event):
            self.cancel()

        @self.kb.add('left')
        def _(event):
            self._switch_game(-1)

        @self.kb.add('right')
        def _(event):
            self._switch_game(1)

        @self.kb.add('tab')
        def _(event):
            self._cycle_sort()

        if not any(it.key.lower() == 's' for it in self.items):

            @self.kb.add('s')
            @self.kb.add('S')
            def _(event):
                self._cycle_sort()

    def _find_game_idx(self, game_id: str) -> int | None:
        return next((idx for idx, g in enumerate(self.games) if g.id == game_id), None)

    @property
    def current_game(self) -> HighscoreTab | None:
        """Currently viewed game tab."""
        return self.games[self.game_idx % len(self.games)] if self.games else None

    @property
    def current_specs(self) -> Sequence[StatSpec]:
        """Stat specifications for the currently viewed game."""
        return self.current_game.stat_specs if self.current_game else ()

    @property
    def active_sort_spec(self) -> StatSpec | None:
        """Active sort specification for the current game table."""
        specs = self.current_specs
        return specs[self.sort_idx % len(specs)] if specs else None

    def select_game(self, game_id: str) -> None:
        """Focus the tab matching `game_id` if present."""
        if (idx := self._find_game_idx(game_id)) is not None:
            self.game_idx = idx
            self.sort_idx = 0
            self._refresh_labels()

    def _build_items(self) -> list[ScreenItem]:
        items: list[ScreenItem] = []
        if len(self.current_specs) > 1 and self.active_sort_spec:
            items.append(ScreenItem('s', f'Sort by: {self.active_sort_spec.label}', value='sort'))
        if len(self.games) > 1 and self.current_game:
            items.append(ScreenItem('g', f'Game: {self.current_game.title}', value='game'))
        items.append(ScreenItem('b', 'Back', value='back'))
        return items

    def _refresh_labels(self) -> None:
        current_value = self.items[self.selected_idx].value if self.items else None
        self.items = self._build_items()
        self.selected_idx = next(
            (i for i, item in enumerate(self.items) if item.value == current_value),
            0,
        )

    def _cycle_sort(self) -> None:
        if len(self.current_specs) > 1:
            self.sort_idx = (self.sort_idx + 1) % len(self.current_specs)
            self._refresh_labels()

    def _switch_game(self, delta: int) -> None:
        if len(self.games) > 1:
            self.game_idx = (self.game_idx + delta) % len(self.games)
            self.sort_idx = 0
            self._refresh_labels()

    def _handle_action(self, item: ScreenItem) -> None:
        if item.value == 'sort':
            self._cycle_sort()
        elif item.value == 'game':
            self._switch_game(1)
        elif item.value == 'back':
            self.cancel()

    def cancel(self) -> None:
        """Close the highscore view."""
        self._on_close()

    def _tab_title(self, game: HighscoreTab) -> str:
        return f'◀  {game.title}  ▶' if len(self.games) > 1 else game.title

    def render_table(self, color: bool = True) -> list[str]:
        """Render formatted highscore table with borders and sorted entries."""
        game = self.current_game
        if game is None:
            return [center_line('No games available.')]

        specs = self.current_specs
        sort_spec = self.active_sort_spec
        entries = self.store.get_entries(
            game.id,
            specs,
            sort_by=sort_spec.key if sort_spec else None,
            limit=self.MAX_ROWS,
        )

        headers = ['#', 'Name']
        for spec in specs:
            arrow = (' ▼' if spec.reverse else ' ▲') if spec == sort_spec else ''
            headers.append(f'{spec.label}{arrow}')

        rows = [
            [f'{rank}.', entry.name, *(spec.format(entry.stats.get(spec.key)) for spec in specs)]
            for rank, entry in enumerate(entries, start=1)
        ]

        # reserve 2 chars for sort indicator so column widths don't shift when toggling sort
        widths = [
            max(4, len(headers[0]), *(len(r[0]) for r in rows)),
            max(12, len(headers[1]), *(len(r[1]) for r in rows)),
            *(max(4, len(spec.label) + 2, *(len(r[i + 2]) for r in rows)) for i, spec in enumerate(specs)),
        ]

        tab_title = self._tab_title(game)
        total_content_width = sum(widths) + 3 * (len(headers) - 1) + 4
        title_width = len(strip_ansi(tab_title)) + 6
        if title_width > total_content_width:
            widths[1] += title_width - total_content_width

        def _fmt(cells: Sequence[str]) -> str:
            cols = [
                cells[0].rjust(widths[0]),
                cells[1].ljust(widths[1]),
                *(cells[i].rjust(widths[i]) for i in range(2, len(cells))),
            ]
            return '  ' + '   '.join(cols) + '  '

        header_row = _fmt(headers)
        border = format_border(len(header_row))

        lines = [
            center_line(colored(tab_title, 'cyan', attrs=['bold']) if color else tab_title),
            center_line(border),
            center_line(colored(header_row, 'yellow', attrs=['bold']) if color else header_row),
            center_line(border),
        ]
        if not rows:
            lines.append(center_line('No highscores yet.'))
        else:
            for r in rows:
                lines.append(center_line(colorize_suits(_fmt(r), color=color)))
        lines.append(center_line(border))
        return lines

    def render_content(self, color: bool = True) -> list[str]:
        """Combine rendered table and action items."""
        return [*self.render_table(color=color), '', *super().render_content(color=color)]

    def handle_mouse(self, mouse_event: MouseEvent) -> bool:
        """Support clicking column headers to sort or tab arrows to switch games."""
        if mouse_event.event_type == MouseEventType.MOUSE_UP and mouse_event.button == MouseButton.LEFT:
            lines = self.render(color=False).split('\n')
            y, x = mouse_event.position.y, mouse_event.position.x
            if 0 <= y < len(lines):
                line = lines[y]
                if len(self.games) > 1 and line.strip().startswith('◀') and line.strip().endswith('▶'):
                    left_pos = line.find('◀')
                    right_pos = line.find('▶')
                    if left_pos != -1 and left_pos - 1 <= x <= left_pos + 1:
                        self._switch_game(-1)
                        return True
                    if right_pos != -1 and right_pos - 1 <= x <= right_pos + 1:
                        self._switch_game(1)
                        return True
                if line.strip().startswith('#') and 'Name' in line:
                    search_from = line.find('Name') + len('Name')
                    for idx, spec in enumerate(self.current_specs):
                        pos = line.find(spec.label, search_from)
                        if pos != -1:
                            if pos <= x < pos + len(spec.label) + 2:
                                self.sort_idx = idx
                                self._refresh_labels()
                                return True
                            search_from = pos + len(spec.label)
        return super().handle_mouse(mouse_event)
