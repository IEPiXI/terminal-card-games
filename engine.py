from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from prompt_toolkit import Application
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.key_binding import DynamicKeyBindings, KeyBindings, merge_key_bindings
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import Window
from prompt_toolkit.mouse_events import MouseEvent

from core.game import Game
from core.highscore import DEFAULT_HIGHSCORE_PATH, HighscoreStore, StatSpec
from core.mouse import MouseTextControl
from menu.base import Screen, ScreenItem
from menu.confirm_screen import ConfirmScreen
from menu.highscore_screen import HighscoreScreen
from menu.main_menu import TCGMenu
from menu.win_screen import WinScreen


class State(Enum):
    """Application runtime state."""

    MENU = auto()
    GAME = auto()


@dataclass(frozen=True)
class GameSpec:
    """Specification for a playable card game in the engine."""

    id: str
    title: str
    game_cls: type[Game]
    shortcut: str
    stat_specs: Sequence[StatSpec] = ()

    def __post_init__(self):
        if not self.stat_specs:
            object.__setattr__(self, 'stat_specs', getattr(self.game_cls, 'stat_specs', ()))


class GameEngine:
    """Core terminal game engine managing state transitions and event loop."""

    def __init__(
        self,
        games: Sequence[GameSpec],
        highscore_path: Path | str = DEFAULT_HIGHSCORE_PATH,
    ):
        self.games: dict[str, GameSpec] = {g.id: g for g in games}
        self.state: State = State.MENU
        self.game: Game | None = None
        self.current_game_id: str | None = None
        self._won_game_synced: Game | None = None
        self._won_stats: dict[str, int | float] | None = None
        self.confirm_screen: ConfirmScreen | None = None
        self.highscore_screen: HighscoreScreen | None = None
        self.app: Application | None = None

        self.highscore_store = HighscoreStore(path=highscore_path)

        menu_items = [ScreenItem(g.shortcut, g.title, g.id) for g in games]
        self.menu = TCGMenu(
            menu_items,
            on_select=self._on_menu_select,
            on_quit=self.prompt_quit,
            on_highscores=self.open_highscores,
        )
        self.win_screen = WinScreen(
            on_select=self._on_win_select,
            on_quit=self.prompt_quit,
            on_save_score=self._save_current_highscore,
        )

        self.kb = KeyBindings()
        self._setup_keybindings()

    @property
    def is_game(self) -> bool:
        return self.state == State.GAME and self.game is not None

    @property
    def is_won(self) -> bool:
        return self.is_game and self.game.is_won()

    @property
    def is_confirm(self) -> bool:
        return self.confirm_screen is not None

    @property
    def is_highscore(self) -> bool:
        return self.highscore_screen is not None

    @property
    def is_playing(self) -> bool:
        return self.is_game and not self.is_won and not self.is_confirm and not self.is_highscore

    @property
    def active_view(self) -> Screen | Game:
        """Return the currently active screen or game instance."""
        if self.is_confirm:
            return self.confirm_screen
        if self.is_highscore:
            return self.highscore_screen
        if self.is_won:
            self._sync_win_screen()
            return self.win_screen
        if self.is_game:
            return self.game
        return self.menu

    def _reset_win_sync(self) -> None:
        self._won_game_synced = None
        self._won_stats = None

    def _sync_win_screen(self) -> None:
        """Configure win screen once when a game is won."""
        if self.game is not None and self._won_game_synced is not self.game:
            self._won_game_synced = self.game
            self._won_stats = self.game.get_stats()
            self.win_screen.configure_win(
                hud_items=self.game.board.get_hud_items(),
                prompt_name=bool(self._won_stats),
            )

    def to_menu(self):
        """Switch to menu state."""
        self._reset_win_sync()
        self.state = State.MENU

    def to_game(self, game: Game, game_id: str | None = None):
        """Switch to active game state."""
        self.game = game
        if game_id is not None:
            self.current_game_id = game_id
        elif self.game is not None:
            for gid, spec in self.games.items():
                if isinstance(self.game, spec.game_cls):
                    self.current_game_id = gid
                    break
        self._reset_win_sync()
        self.state = State.GAME

    def start_game(self, game_id: str):
        """Launch the specified game."""
        if game_id in self.games:
            self.to_game(self.games[game_id].game_cls(), game_id=game_id)

    def open_highscores(self, game_id: str | None = None):
        """Open the highscore overlay screen."""
        active_game_id = self.current_game_id if self.is_game else None
        target = game_id or active_game_id or (self.menu.get_selected_game() if self.games else None)
        self.highscore_screen = HighscoreScreen(
            list(self.games.values()),
            store=self.highscore_store,
            on_close=self._close_highscores,
            on_quit=self.prompt_quit,
            initial_game_id=target,
        )

    def _close_highscores(self):
        self.highscore_screen = None

    def _restart_current_game(self):
        if self.game:
            self.game.restart()
            self._reset_win_sync()

    def _save_current_highscore(self, player_name: str):
        if self.game and self.current_game_id:
            stats = self._won_stats if self._won_stats is not None else self.game.get_stats()
            self.highscore_store.add_entry(self.current_game_id, player_name, stats)

    def _on_menu_select(self, item: ScreenItem):
        self.start_game(item.value)

    def _on_win_select(self, item: ScreenItem):
        if item.value == 'restart':
            self._restart_current_game()
        elif item.value == 'menu':
            self.to_menu()
        elif item.value == 'highscores':
            self.open_highscores(self.current_game_id)

    def confirm(self, message: str, action: Callable[[], None]):
        """Prompt user to confirm before running action."""

        def _resolve(confirmed: bool):
            self.confirm_screen = None
            if confirmed:
                action()

        self.confirm_screen = ConfirmScreen(message, on_close=_resolve)

    def prompt_quit(self, exit_action: Callable[[], None] | None = None):
        """Prompt user to confirm quitting."""
        action = exit_action or self.exit
        self.confirm('Do you really want to quit?', action)

    def exit(self):
        """Exit the application."""
        if self.app is not None:
            self.app.exit()

    def _setup_keybindings(self):
        can_quit = Condition(
            lambda: (
                not self.is_confirm and not (self.is_won and not self.is_highscore and self.win_screen.is_entering_name)
            )
        )
        is_playing = Condition(lambda: self.is_playing)

        @self.kb.add('c-c')
        def _(event):
            event.app.exit()

        @self.kb.add('q', filter=can_quit)
        def _(event):
            self.prompt_quit(exit_action=event.app.exit)

        @self.kb.add('m', filter=is_playing)
        def _(event):
            if self.game.is_game_over():
                self.to_menu()
            else:
                self.confirm('Return to the main menu?', self.to_menu)

        @self.kb.add('r', filter=is_playing)
        def _(event):
            if self.game.is_game_over():
                self._restart_current_game()
            else:
                self.confirm('Reset the current game?', self._restart_current_game)

    def render(self, color: bool = True) -> str:
        """Render active screen depending on state."""
        return self.active_view.render(color=color)

    def handle_mouse_event(self, mouse_event: MouseEvent) -> bool:
        """Delegate mouse event directly to the active screen or game."""
        return self.active_view.handle_mouse(mouse_event)

    def run(self):
        """Run the unified prompt_toolkit application loop."""
        text_control = MouseTextControl(
            on_mouse_event=self.handle_mouse_event,
            text=lambda: ANSI(self.render()),
            focusable=False,
            show_cursor=False,
        )
        layout = Layout(Window(content=text_control))
        combined_kb = merge_key_bindings(
            [
                self.kb,
                DynamicKeyBindings(lambda: self.active_view.kb),
            ]
        )
        self.app = Application(
            layout=layout,
            key_bindings=combined_kb,
            full_screen=True,
            refresh_interval=0.1,
            mouse_support=True,
        )
        self.app.ttimeoutlen = 0.05
        self.app.run()
