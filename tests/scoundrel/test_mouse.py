import unittest

from core.card import Card, Rank, Suit
from scoundrel.game import ScoundrelGame
from tests.core.test_mouse import make_click
from tests.scoundrel.test_board_and_game import set_room


class TestScoundrelMouse(unittest.TestCase):
    def setUp(self):
        self.game = ScoundrelGame()
        self.board = self.game.board

    def _click_cell(self, row: int, col: int, y_offset: int = 1) -> bool:
        x = col * 6 + 2
        y = self.board.get_header_height() + (0 if row == 0 else 6) + y_offset
        return self.game.handle_mouse(make_click(x, y))

    def test_click_dungeon_avoids_room_once(self):
        self.assertTrue(self._click_cell(0, 0))
        self.assertTrue(self.board.avoided_last_turn)
        self.assertFalse(self._click_cell(0, 0))

    def test_select_and_move_via_mouse(self):
        w5 = Card(Rank.FIVE, Suit.DIAMOND)
        m8 = Card(Rank.EIGHT, Suit.SPADE)
        p4 = Card(Rank.FOUR, Suit.HEART)
        set_room(self.board, w5, m8, p4, Card(Rank.TWO, Suit.CLUB))

        # equip weapon, fight barehanded via discard, drink potion via discard
        self.assertTrue(self._click_cell(0, 2))
        self.assertTrue(self._click_cell(1, 2))
        self.assertEqual(self.board.equipped_weapon, w5)

        self.assertTrue(self._click_cell(0, 3))
        self.assertTrue(self._click_cell(0, 7))
        self.assertEqual(self.board.health, 12)

        self.assertTrue(self._click_cell(0, 4))
        self.assertTrue(self._click_cell(0, 7))
        self.assertEqual(self.board.health, 16)

    def test_double_click_auto_resolves_room_card(self):
        w6 = Card(Rank.SIX, Suit.DIAMOND)
        m9 = Card(Rank.NINE, Suit.CLUB)
        set_room(self.board, w6, m9, Card(Rank.THREE, Suit.HEART), Card(Rank.TWO, Suit.SPADE))

        self.assertTrue(self._click_cell(0, 2))
        self.assertTrue(self._click_cell(0, 2))
        self.assertEqual(self.board.equipped_weapon, w6)
        self.assertEqual(self.board.current_selection, (0, 3))
        self.assertFalse(self.board.current_pile.is_selected)

        self.assertTrue(self._click_cell(0, 3))
        self.assertTrue(self._click_cell(0, 3))
        self.assertEqual(self.board.health, 17)
        self.assertEqual(self.board.slain_monsters, [m9])
