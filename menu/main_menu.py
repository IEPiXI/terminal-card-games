from collections.abc import Callable, Sequence

from menu.base import ScreenItem, SelectableScreen, SelectHandler

TCG_BANNER: str = """\
     ┌─────────┐                                           ┌─────────┐
     │ A ♠     │       ████████╗  ██████╗   ██████╗        │ Q ♦     │
     │         │       ╚══██╔══╝ ██╔════╝  ██╔════╝        │         │
     │   ┌─────┴───┐      ██║    ██║       ██║  ███╗   ┌───┴─────┐   │
     │   │ K ♥     │      ██║    ██║       ██║   ██║   │ J ♣     │   │
     │   │         │      ██║    ╚██████╗  ╚██████╔╝   │         │ ♦ │
     └───┤    ♥    │      ╚═╝     ╚═════╝   ╚═════╝    │    ♣    ├───┘
         │         │        TERMINAL CARD GAMES        │         │
         │     K ♥ │                                   │     J ♣ │
         └─────────┘           ♠   ♥   ♦   ♣           └─────────┘"""


class TCGMenu(SelectableScreen):
    """Main menu screen displaying the TCG logo and game selection."""

    banner: str = TCG_BANNER
    title: str = 'G A M E S'
    hints: tuple[ScreenItem, ...] = (
        ScreenItem('Enter', 'Play'),
        ScreenItem('h', 'Highscores'),
        ScreenItem('q', 'Quit'),
    )

    def __init__(
        self,
        items: Sequence[ScreenItem] | None = None,
        on_select: SelectHandler | None = None,
        on_quit: Callable[[], None] | None = None,
        on_highscores: Callable[[], None] | None = None,
    ) -> None:
        self._on_highscores = on_highscores
        super().__init__(items=items, on_select=on_select, on_quit=on_quit)

        @self.kb.add('h')
        @self.kb.add('H')
        def _(event):
            self.open_highscores()

    def open_highscores(self) -> None:
        """Open highscore screen if callback is registered."""
        if self._on_highscores:
            self._on_highscores()

    def handle_hint(self, key: str) -> bool:
        """Handle 'h' click on footer hint."""
        if key == 'h':
            self.open_highscores()
            return True
        return False

    def get_selected_game(self) -> str:
        """Return identifier of currently selected game."""
        return self.get_selected_item().value
