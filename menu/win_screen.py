from __future__ import annotations

from collections.abc import Callable, Sequence

from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import MouseEvent
from termcolor import colored

from core.hud import HUDItem, format_stat_row
from menu.base import ScreenItem, SelectableScreen, SelectHandler, center_line, render_hints

WIN_BANNER: str = """\
     ┌─────────┐                                           ┌─────────┐
     │ A ♠     │        ██╗   ██╗ ██████╗ ██╗   ██╗        │ Q ♦     │
     │         │        ╚██╗ ██╔╝██╔═══██╗██║   ██║        │         │
     │   ┌─────┴───┐     ╚████╔╝ ██║   ██║██║   ██║    ┌───┴─────┐   │
     │   │ K ♥     │      ╚██╔╝  ██║   ██║██║   ██║    │ J ♣     │   │
     │   │         │       ██║   ╚██████╔╝╚██████╔╝    │         │ ♦ │
     └───┤    ♥    │       ╚═╝    ╚═════╝  ╚═════╝     │    ♣    ├───┘
         │         │                                   │         │
         │     K ♥ │     ██╗    ██╗██╗███╗   ██╗██╗    │     J ♣ │
         └─────────┘     ██║    ██║██║████╗  ██║██║    └─────────┘
                         ██║ █╗ ██║██║██╔██╗ ██║██║
                         ██║███╗██║██║██║╚██╗██║╚═╝
                         ╚███╔███╔╝██║██║ ╚████║██╗
                          ╚══╝╚══╝ ╚═╝╚═╝  ╚═══╝╚═╝"""


class NamePrompt:
    """Reusable inline text prompt for entering a player's name after winning."""

    MAX_LEN: int = 15
    hints: tuple[ScreenItem, ...] = (
        ScreenItem('Enter', 'Save / Skip'),
        ScreenItem('Esc', 'Skip'),
    )

    def __init__(self, on_submit: Callable[[str], None] | None = None) -> None:
        self._on_submit = on_submit
        self.active: bool = False
        self.name: str = ''
        self.saved: bool = False
        self.kb = KeyBindings()
        self._setup_keybindings()

    def reset(self, active: bool = True) -> None:
        """Reset input buffer and configure active status."""
        self.active = active
        self.name = ''
        self.saved = False

    def _setup_keybindings(self) -> None:
        @self.kb.add('enter')
        def _(event):
            clean = self.name.strip()
            if clean and self._on_submit:
                self._on_submit(clean)
                self.saved = True
            self.active = False

        @self.kb.add('escape')
        def _(event):
            self.name = ''
            self.active = False

        @self.kb.add('backspace')
        def _(event):
            self.name = self.name[:-1]

        @self.kb.add(Keys.Any)
        def _(event):
            char = str(getattr(event, 'data', ''))
            if len(char) == 1 and char.isprintable() and len(self.name) < self.MAX_LEN:
                self.name += char

    def render_hints(self) -> str:
        """Render prompt navigation hints."""
        return render_hints(*self.hints)

    def render_line(self, color: bool = True) -> str:
        """Render the single-line name input prompt or saved confirmation."""
        if self.active:
            text = f'Enter your name: {self.name}_'
            return center_line(colored(text, 'yellow', attrs=['bold']) if color else text)
        if self.saved:
            text = f'Highscore saved for {self.name.strip()}!'
            return center_line(colored(text, 'green') if color else text)
        return ''


class WinScreen(SelectableScreen):
    """Victory screen displayed when a game is completed."""

    banner: str = WIN_BANNER
    title: str = '♠   ♥   Congratulations!   ♦   ♣\nYou completed the game!'

    items: tuple[ScreenItem, ...] = (
        ScreenItem('r', 'Play Again', value='restart'),
        ScreenItem('h', 'Highscores', value='highscores'),
        ScreenItem('m', 'Main Menu', value='menu'),
    )

    hints: tuple[ScreenItem, ...] = (
        ScreenItem('Enter', 'Select'),
        ScreenItem('q', 'Quit'),
    )

    def __init__(
        self,
        items: Sequence[ScreenItem] | None = None,
        on_select: SelectHandler | None = None,
        on_quit: Callable[[], None] | None = None,
        on_save_score: Callable[[str], None] | None = None,
    ) -> None:
        self.hud_items: Sequence[HUDItem] = ()
        self.name_prompt = NamePrompt(on_submit=on_save_score)
        self._menu_kb = KeyBindings()
        super().__init__(items=items, on_select=on_select, on_quit=on_quit)

    @property
    def is_entering_name(self) -> bool:
        """True if the player is currently typing their name."""
        return self.name_prompt.active

    @property
    def kb(self) -> KeyBindings:
        """Active keybindings, swapping to name prompt when typing name."""
        return self.name_prompt.kb if self.is_entering_name else self._menu_kb

    @kb.setter
    def kb(self, value: KeyBindings) -> None:
        self._menu_kb = value

    def configure_win(self, hud_items: Sequence[HUDItem] = (), prompt_name: bool = False) -> None:
        """Set final game HUD stats and activate the name prompt if applicable."""
        self.hud_items = tuple(hud_items)
        self.selected_idx = 0
        self.name_prompt.reset(active=prompt_name)

    def render_hints(self) -> str:
        """Render prompt hints if typing name, otherwise standard menu hints."""
        return self.name_prompt.render_hints() if self.is_entering_name else super().render_hints()

    def render_content(self, color: bool = True) -> list[str]:
        """Render final stats, name entry prompt, and action menu."""
        lines: list[str] = []
        if self.hud_items:
            lines.append(center_line(format_stat_row(self.hud_items, width=28, color=color)))
            lines.append('')
        prompt_line = self.name_prompt.render_line(color=color)
        if self.is_entering_name:
            lines.append(prompt_line)
            return lines
        if prompt_line:
            lines.extend([prompt_line, ''])
        lines.extend(super().render_content(color=color))
        return lines

    def handle_mouse(self, mouse_event: MouseEvent) -> bool:
        """Ignore mouse interaction while entering name."""
        return False if self.is_entering_name else super().handle_mouse(mouse_event)
