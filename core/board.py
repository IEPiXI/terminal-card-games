from collections.abc import Sequence

from termcolor import colored

from core.hud import HUDItem, render_hud
from core.pile import Pile


class Board:
    """Generic grid-based card game board."""

    INDICATOR = '  /\\  '

    board: list[list[Pile]]
    current_selection: tuple[int, int]

    def __init__(self):
        self.reset()

    @property
    def current_pile(self) -> Pile:
        row, col = self.current_selection
        return self.board[row][col]

    def is_won(self) -> bool:
        """Return True if the board satisfies the win condition. Default is False."""
        return False

    def is_game_over(self) -> bool:
        """Return True if the game has ended (won or lost). Defaults to is_won()."""
        return self.is_won()

    def reset(self):
        """Reset the board to its initial state."""
        self.board = []
        self.current_selection = (0, 0)

    # --- navigation ---

    def _move_cursor(self, row: int, col: int):
        """Transition cursor to (row, col) if it is a new, navigable coordinate."""
        if (row, col) != self.current_selection and self.is_navigable(row, col):
            self._on_leave(*self.current_selection)
            self.current_selection = (row, col)
            self._on_enter(row, col)

    def navigate_board(self, direction: str):
        """Move the cursor one step, automatically skipping non-navigable cells."""
        deltas = {'up': (-1, 0), 'down': (1, 0), 'left': (0, -1), 'right': (0, 1)}
        d_row, d_col = deltas.get(direction, (0, 0))

        def step(r: int, c: int) -> tuple[int, int]:
            r = (r + d_row) % len(self.board)
            c = (c + d_col) % len(self.board[r]) if d_col else min(c, len(self.board[r]) - 1)
            return r, c

        new = step(*self.current_selection)
        seen = {self.current_selection}
        while not self.is_navigable(*new) and new not in seen:
            seen.add(new)
            new = step(*new)

        self._move_cursor(*new)

    def navigate_to_coordinate(self, row: int, col: int):
        """Jump the cursor directly to a grid coordinate if navigable."""
        self._move_cursor(row, col)

    # --- hooks ---

    def is_navigable(self, row: int, col: int) -> bool:
        """Return False to skip this cell (e.g. visual spacers)."""
        if 0 <= row < len(self.board) and 0 <= col < len(self.board[row]):
            return not self.board[row][col].is_none()
        return False

    def get_hud_items(self) -> Sequence[HUDItem]:
        """Hook for games to provide live HUD stat items (e.g. [HUDItem('Time', timer), HUDItem('Moves', count)])."""
        return []

    def get_stats(self) -> dict[str, int | float]:
        """Return raw end-of-game stat values keyed by StatSpec.key."""
        return {}

    def get_header_lines(self) -> list[str]:
        """Render any header lines above the board (empty if no HUD items)."""
        return render_hud(self.get_hud_items(), self.get_width())

    def get_header_height(self) -> int:
        """Return the total height in lines of the header above the board."""
        return len(self.get_header_lines())

    def get_width(self) -> int:
        """Return total width of the board in characters based on columns."""
        return max((len(row) for row in self.board), default=0) * Pile.WIDTH

    def get_row_height(self, row: int) -> int:
        """Return the total height in lines of a board row, including the indicator line."""
        if not (0 <= row < len(self.board)):
            return Pile.HEIGHT + 1
        max_h = max((p.get_height() for p in self.board[row]), default=Pile.HEIGHT)
        return max_h + 1

    def _on_leave(self, row: int, col: int):
        """Called when the cursor leaves a cell. Override for deselect logic."""

    def _on_enter(self, row: int, col: int):
        """Called when the cursor enters a cell. Override for select logic."""

    def _pile_indicator(self, pile: Pile) -> tuple[str, str | None] | None:
        """Return (indicator_text, color_or_None) to show beneath a pile, or None."""
        if pile is self.current_pile:
            return (self.INDICATOR, None)
        return None

    # --- rendering ---

    def _build_grid(self, piles: list[Pile]) -> list[list[str]]:
        """Build a 2D character grid for a row of piles, including indicators."""
        pile_strings = [p.get_print_string() for p in piles]
        max_height = max((len(p) for p in pile_strings), default=1)
        grid = [[' ' * Pile.WIDTH] * len(piles) for _ in range(max_height + 1)]

        for col, (pile, lines) in enumerate(zip(piles, pile_strings)):
            for row_idx, line in enumerate(lines):
                grid[row_idx][col] = line[0]

            indicator = self._pile_indicator(pile)
            if indicator:
                text, color = indicator
                grid[len(lines)][col] = colored(text, color) if color else text

        return grid

    def get_print_string(self) -> list[list[str]]:
        """Render all board rows, preceded by any header lines."""
        result = [[line] for line in self.get_header_lines()]
        for row in self.board:
            result.extend(self._build_grid(row))
        return result


class SelectableBoard(Board):
    """Board with cursor-hover selection and source-pile (`from_pile`) tracking."""

    from_pile: Pile | None

    def reset(self):
        """Reset board state and clear any active source-pile selection."""
        super().reset()
        self.from_pile = None

    def deselect_from_pile(self):
        """Clear the chosen source pile and restore cursor highlight."""
        if self.from_pile is None:
            return
        self.from_pile.deselect()
        self.from_pile = None
        self.current_pile.select()

    def _on_leave(self, row: int, col: int):
        pile = self.board[row][col]
        if self.from_pile != pile:
            pile.deselect()

    def _on_enter(self, row: int, col: int):
        self.board[row][col].select()

    def _pile_indicator(self, pile: Pile) -> tuple[str, str | None] | None:
        is_chosen = self.from_pile == pile
        if pile.is_selected or is_chosen:
            color = 'yellow' if (pile.is_selected and is_chosen) else ('red' if is_chosen else None)
            return (self.INDICATOR, color)
        return None
