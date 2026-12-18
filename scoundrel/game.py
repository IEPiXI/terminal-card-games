from core.game import Game
from core.highscore import StatSpec
from core.timer import GameTimer
from scoundrel.board import Board
from scoundrel.mouse import ScoundrelMouseController


class ScoundrelGame(Game):
    """Scoundrel rogue-like terminal card game."""

    stat_specs = (
        StatSpec('score', 'Score', reverse=True),
        StatSpec('time', 'Time', formatter=GameTimer.format_seconds),
    )

    def __init__(self):
        super().__init__(Board())

    def create_mouse_controller(self) -> ScoundrelMouseController:
        return ScoundrelMouseController(self.board)

    def setup_keybindings(self):
        @self.kb.add('enter')
        @self.kb.add('space')
        def _(event):
            pile = self.board.current_pile
            if self.board.from_pile is not None and self.board.can_move_to(pile):
                self.board.choose_pile()
            elif pile in self.board.room:
                if not pile.is_empty():
                    self.board.deselect_from_pile()
                self.board.auto_resolve_card()
            else:
                self.board.choose_pile()

        @self.kb.add('escape')
        def _(event):
            self.board.deselect_from_pile()

        @self.kb.add('b')
        def _(event):
            self.board.fight_monster(use_weapon=False)

        @self.kb.add('v')
        def _(event):
            self.board.avoid_room()

        # jump directly to room cards 1..4
        for idx in range(Board.ROOM_SIZE):

            @self.kb.add(str(idx + 1))
            def _(event, c=Board.ROOM_START_COL + idx):
                self.board.navigate_to_coordinate(0, c)

        # jump directly to dungeon, weapon, and discard piles
        jump_map = {
            '0': (0, Board.DUNGEON_COL),
            'd': (0, Board.DUNGEON_COL),
            '5': (1, Board.WEAPON_COL),
            'e': (1, Board.WEAPON_COL),
            '6': (0, Board.DISCARD_COL),
            'x': (0, Board.DISCARD_COL),
        }
        for key, (r, c) in jump_map.items():

            @self.kb.add(key)
            def _(event, row=r, col=c):
                self.board.navigate_to_coordinate(row, col)
