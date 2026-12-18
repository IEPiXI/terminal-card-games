import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from prompt_toolkit.keys import Keys

from core.card import Card, Rank, Suit
from engine import GameEngine, GameSpec
from scoundrel.board import Board
from scoundrel.game import ScoundrelGame
from scoundrel.pile import is_monster, is_potion, is_weapon
from tests.core.test_engine_and_menu import trigger_key


def set_room(board: Board, *cards: Card | None):
    """Replace the room slots with face-up cards and reset per-turn flags."""
    for i, pile in enumerate(board.room):
        card = cards[i] if i < len(cards) else None
        if card is not None:
            card.face_up = True
            pile.cards = [card]
        else:
            pile.cards = []
        pile.reset_selection()
    board.cards_taken_this_turn = 0
    board.potion_used_this_turn = False


class TestScoundrelBoard(unittest.TestCase):
    def setUp(self):
        self.board = Board()

    def test_initial_deck_composition_and_deal(self):
        all_cards = [*self.board.dungeon_pile.cards, *(c for p in self.board.room for c in p.cards)]
        self.assertEqual(len(all_cards), 44)
        self.assertEqual(len(self.board.dungeon_pile), 40)
        self.assertEqual(self.board.room_card_count, 4)
        self.assertEqual(sum(1 for c in all_cards if is_monster(c)), 26)
        self.assertEqual(sum(1 for c in all_cards if is_weapon(c)), 9)
        self.assertEqual(sum(1 for c in all_cards if is_potion(c)), 9)
        self.assertTrue(all(p.get_top_card().face_up for p in self.board.room))
        self.assertEqual(self.board.health, 20)

    def test_avoid_room_restrictions(self):
        initial_room = [p.get_top_card() for p in self.board.room]
        self.assertTrue(self.board.avoid_room())
        self.assertEqual(self.board.dungeon_pile.cards[:4], initial_room[::-1])
        self.assertTrue(all(not c.face_up for c in self.board.dungeon_pile.cards[:4]))

        # cannot avoid twice in a row
        self.assertFalse(self.board.avoid_room())

        # cannot avoid with an empty dungeon
        self.board.avoided_last_turn = False
        self.board.dungeon_pile.cards.clear()
        self.assertFalse(self.board.avoid_room())

        # cannot avoid after taking a card
        self.board.reset()
        set_room(
            self.board,
            Card(Rank.FIVE, Suit.DIAMOND),
            Card(Rank.THREE, Suit.CLUB),
            Card(Rank.FOUR, Suit.CLUB),
            Card(Rank.SIX, Suit.CLUB),
        )
        self.board.equip_weapon(self.board.room[0])
        self.assertFalse(self.board.can_avoid_room())

    def test_weapon_equip_and_replacement(self):
        w5, m8 = Card(Rank.FIVE, Suit.DIAMOND), Card(Rank.EIGHT, Suit.SPADE)
        w7 = Card(Rank.SEVEN, Suit.DIAMOND)
        set_room(self.board, w5, m8, w7, Card(Rank.TWO, Suit.CLUB))

        self.assertTrue(self.board.equip_weapon(self.board.room[0]))
        self.assertTrue(self.board.fight_monster(self.board.room[1], use_weapon=True))
        self.assertEqual(self.board.health, 17)
        self.assertEqual(self.board.slain_monsters, [m8])

        # replacing discards previous weapon and slain stack face-down
        self.assertTrue(self.board.equip_weapon(self.board.room[2]))
        self.assertEqual(self.board.equipped_weapon, w7)
        self.assertEqual(self.board.slain_monsters, [])
        self.assertIn(w5, self.board.discard_pile.cards)
        self.assertIn(m8, self.board.discard_pile.cards)
        self.assertTrue(all(not c.face_up for c in self.board.discard_pile.cards))

    def test_weapon_limit_and_barehanded_fallback(self):
        self.board.dungeon_pile.cards.clear()
        set_room(
            self.board,
            Card(Rank.FIVE, Suit.DIAMOND),
            Card(Rank.SIX, Suit.CLUB),
            Card(Rank.QUEEN, Suit.SPADE),
            Card(Rank.FOUR, Suit.SPADE),
        )
        self.board.equip_weapon(self.board.room[0])
        self.assertTrue(self.board.fight_monster(self.board.room[1], use_weapon=True))
        self.assertEqual(self.board.health, 19)

        # queen (12) > 6: blocked with weapon, must fight barehanded; weapon remains usable for <= 6
        self.assertFalse(self.board.fight_monster(self.board.room[2], use_weapon=True))
        self.assertTrue(self.board.fight_monster(self.board.room[2], use_weapon=False))
        self.assertEqual(self.board.health, 7)

        self.assertTrue(self.board.fight_monster(self.board.room[3], use_weapon=True))
        self.assertEqual(self.board.health, 7)
        self.assertTrue(self.board.can_fight_with_weapon(Card(Rank.FOUR, Suit.CLUB, face_up=True)))

    def test_health_potion_once_per_turn_and_cap(self):
        self.board.health = 14
        set_room(
            self.board,
            Card(Rank.FIVE, Suit.HEART),
            Card(Rank.FOUR, Suit.HEART),
            Card(Rank.NINE, Suit.HEART),
            Card(Rank.TWO, Suit.CLUB),
        )
        self.assertTrue(self.board.use_potion(self.board.room[0]))
        self.assertEqual(self.board.health, 19)

        # second potion in same turn is discarded for 0
        self.assertTrue(self.board.use_potion(self.board.room[1]))
        self.assertEqual(self.board.health, 19)

        # 3rd card ends turn and resets potion flag; next potion caps at 20
        self.assertTrue(self.board.fight_monster(self.board.room[3], use_weapon=False))
        self.assertFalse(self.board.potion_used_this_turn)
        self.assertTrue(self.board.use_potion(self.board.room[2]))
        self.assertEqual(self.board.health, 20)

    def test_turn_refill_and_partial_final_room(self):
        kept = Card(Rank.FIVE, Suit.DIAMOND)
        set_room(
            self.board,
            Card(Rank.TWO, Suit.CLUB),
            Card(Rank.THREE, Suit.CLUB),
            Card(Rank.FOUR, Suit.CLUB),
            kept,
        )
        self.board.dungeon_pile.cards = [Card(Rank.FOUR, Suit.HEART)]
        self.board.health = 18

        for i in range(3):
            self.board.fight_monster(self.board.room[i], use_weapon=False)
        self.assertEqual(self.board.room_card_count, 2)
        self.assertEqual(self.board.room[3].get_top_card(), kept)
        self.assertEqual(self.board.cards_taken_this_turn, 0)

        self.board.equip_weapon(self.board.room[3])
        self.assertFalse(self.board.is_won())
        self.board.use_potion(self.board.room[0])
        self.assertTrue(self.board.is_won())
        self.assertEqual(self.board.get_score(), 13)
        self.assertFalse(self.board.timer.is_running)

    def test_win_and_loss_scoring(self):
        # loss: health minus remaining monsters in dungeon + room
        self.board.health = 5
        self.board.dungeon_pile.cards = [Card(Rank.TEN, Suit.SPADE), Card(Rank.SEVEN, Suit.HEART)]
        set_room(self.board, Card(Rank.ACE, Suit.CLUB), Card(Rank.FOUR, Suit.SPADE))
        self.board.fight_monster(self.board.room[0], use_weapon=False)
        self.assertTrue(self.board.is_lost())
        self.assertEqual(self.board.get_score(), -14)

        # win at 20 HP with usable final potion gets bonus
        self.board.reset()
        self.board.dungeon_pile.cards.clear()
        self.board.health = 18
        set_room(self.board, Card(Rank.SIX, Suit.HEART))
        self.board.use_potion(self.board.room[0])
        self.assertEqual(self.board.get_score(), 26)

        # win at 20 HP with discarded 2nd potion gets no bonus
        self.board.reset()
        self.board.dungeon_pile.cards.clear()
        set_room(self.board, Card(Rank.FIVE, Suit.HEART))
        self.board.potion_used_this_turn = True
        self.board.use_potion(self.board.room[0])
        self.assertEqual(self.board.get_score(), 20)

        # win at 20 HP with a monster gets no bonus
        self.board.reset()
        self.board.dungeon_pile.cards.clear()
        self.board.weapon_pile.cards = [Card(Rank.TEN, Suit.DIAMOND, face_up=True)]
        set_room(self.board, Card(Rank.FOUR, Suit.CLUB))
        self.board.fight_monster(self.board.room[0], use_weapon=True)
        self.assertEqual(self.board.get_score(), 20)

    def test_navigation_and_game_over_clears_selection(self):
        w6 = Card(Rank.SIX, Suit.DIAMOND)
        set_room(self.board, w6, Card(Rank.EIGHT, Suit.CLUB), Card(Rank.FOUR, Suit.HEART), Card(Rank.TWO, Suit.SPADE))

        self.board.navigate_to_coordinate(0, 2)
        self.board.choose_pile()
        self.board.navigate_board('down')
        self.assertEqual(self.board.current_selection, (1, 2))
        self.board.choose_pile()
        self.assertEqual(self.board.equipped_weapon, w6)
        self.board.navigate_board('up')
        self.assertEqual(self.board.current_selection, (0, 2))

        self.board.health = 2
        self.board.fight_monster(self.board.room[1], use_weapon=False)
        self.assertTrue(self.board.is_lost())
        self.assertFalse(self.board.current_pile.is_selected)
        self.board.navigate_to_coordinate(0, 4)
        self.assertFalse(self.board.current_pile.is_selected)


class TestScoundrelGame(unittest.TestCase):
    def test_keybindings_and_direct_play(self):
        game = ScoundrelGame()
        board = game.board
        for key, coord in (('1', (0, 2)), ('4', (0, 5)), ('5', (1, 2)), ('0', (0, 0))):
            trigger_key(game.kb, key)
            self.assertEqual(board.current_selection, coord)
        trigger_key(game.kb, 'v')
        self.assertTrue(board.avoided_last_turn)
        self.assertFalse(any('h' in b.keys for b in game.kb.bindings))

        w5, p4, m8 = Card(Rank.FIVE, Suit.DIAMOND), Card(Rank.FOUR, Suit.HEART), Card(Rank.EIGHT, Suit.SPADE)
        set_room(board, w5, p4, m8, Card(Rank.TWO, Suit.CLUB))
        board.health = 16
        board.navigate_to_coordinate(0, 2)

        trigger_key(game.kb, 'c-m')
        self.assertEqual(board.equipped_weapon, w5)
        self.assertEqual(board.current_selection, (0, 3))

        trigger_key(game.kb, ' ')
        self.assertEqual(board.health, 20)
        self.assertEqual(board.current_selection, (0, 4))

        trigger_key(game.kb, 'c-m')
        self.assertEqual(board.health, 17)
        self.assertEqual(board.slain_monsters, [m8])

    def test_render_layout(self):
        game = ScoundrelGame()
        header_lines = game.board.get_header_lines()
        self.assertEqual(len(header_lines[-1]), game.board.get_width())
        self.assertIn('Weapon:', game.render())
        for label in ('Dungeon', '[1]', '[4]', 'Discard'):
            self.assertIn(label, header_lines[-1])

    def test_highscore_integration_and_game_over_shortcuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = GameEngine(
                [GameSpec('scoundrel', 'Scoundrel', ScoundrelGame, '2')],
                highscore_path=Path(tmp) / 'hs.dat',
            )
            engine.highscore_store.add_entry('scoundrel', 'SlowHigh', {'score': 22, 'time': 120})
            engine.highscore_store.add_entry('scoundrel', 'FastHigh', {'score': 22, 'time': 60})
            engine.highscore_store.add_entry('scoundrel', 'Lower', {'score': 15, 'time': 40})
            ranked = engine.highscore_store.get_entries('scoundrel', ScoundrelGame.stat_specs)
            self.assertEqual([e.name for e in ranked], ['FastHigh', 'SlowHigh', 'Lower'])

            engine.start_game('scoundrel')
            board = engine.game.board
            self.assertEqual([item.label for item in board.get_hud_items()], ['Time', 'Health', 'Dungeon'])

            # win saves score through WinScreen prompt
            board.health = 17
            board.dungeon_pile.cards.clear()
            set_room(board)
            win_view = engine.render(color=False)
            self.assertIn('Score: 17', win_view)
            for ch in 'Rogue':
                trigger_key(engine.win_screen.kb, Keys.Any, event=MagicMock(data=ch))
            trigger_key(engine.win_screen.kb, 'c-m')
            entries = engine.highscore_store.get_entries('scoundrel', ScoundrelGame.stat_specs)
            self.assertEqual(entries[2].name, 'Rogue')
            self.assertEqual(entries[2].stats['score'], 17)

            # on loss, r restarts and m returns to menu without confirmation
            engine.start_game('scoundrel')
            engine.game.board.health = 0
            self.assertIn('GAME OVER', '\n'.join(''.join(row) for row in engine.game.board._build_hud_rows()))
            trigger_key(engine.kb, 'r')
            self.assertFalse(engine.is_confirm)
            self.assertEqual(engine.game.board.health, Board.MAX_HEALTH)

            engine.game.board.health = 0
            trigger_key(engine.kb, 'm')
            self.assertFalse(engine.is_confirm)
            self.assertEqual(engine.state.name, 'MENU')
