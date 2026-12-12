from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import MouseButton, MouseEvent, MouseEventType

from core.highscore import HighscoreStore, StatSpec, decode_payload, encode_payload
from core.timer import GameTimer
from engine import GameEngine, GameSpec
from menu.highscore_screen import HighscoreGameTab, HighscoreScreen
from solitaire.game import SolitaireGame
from tests.core.test_engine_and_menu import trigger_key


def _click_text(screen, text: str) -> bool:
    """Simulate a left mouse click on the first occurrence of `text` in `screen`."""
    lines = screen.render(color=False).split('\n')
    y = next(i for i, line in enumerate(lines) if text in line)
    x = lines[y].find(text)
    event = MouseEvent(
        position=MagicMock(x=x, y=y),
        event_type=MouseEventType.MOUSE_UP,
        button=MouseButton.LEFT,
        modifiers=frozenset(),
    )
    return screen.handle_mouse(event)


class TestHighscoreStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'highscores.dat'
        self.specs = (
            StatSpec('time', 'Time', formatter=GameTimer.format_seconds),
            StatSpec('moves', 'Moves'),
            StatSpec('score', 'Score', reverse=True),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_tampering_and_corruption_are_rejected(self):
        blob = encode_payload({'solitaire': [{'name': 'Ace', 'stats': {'time': 45, 'moves': 30}}]})
        self.assertNotIn(b'Ace', blob)

        tampered = bytearray(blob)
        tampered[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            decode_payload(bytes(tampered))

        with self.assertRaises(ValueError):
            decode_payload(blob, secret_key=b'wrong-key')

        self.path.write_bytes(b'invalid-binary-data')
        self.assertEqual(HighscoreStore(self.path).get_entries('solitaire', self.specs), [])

    def test_sorting_tiebreakers_reverse_and_missing_values(self):
        store = HighscoreStore(self.path)
        store.add_entry('solitaire', 'Bob', {'time': 100, 'moves': 40})
        store.add_entry('solitaire', 'Alice', {'time': 75, 'moves': 60})
        store.add_entry('solitaire', 'Charlie', {'time': 75, 'moves': 30})

        self.assertEqual(
            [e.name for e in store.get_entries('solitaire', self.specs, sort_by='time')],
            ['Charlie', 'Alice', 'Bob'],
        )
        self.assertEqual(
            [e.name for e in store.get_entries('solitaire', self.specs, sort_by='moves')],
            ['Charlie', 'Bob', 'Alice'],
        )

        store.add_entry('arcade', 'P1', {'score': 500})
        store.add_entry('arcade', 'P2', {'score': 1000})
        store.add_entry('arcade', 'P3', {})
        self.assertEqual(
            [e.name for e in store.get_entries('arcade', self.specs, sort_by='score')],
            ['P2', 'P1', 'P3'],
        )

    def test_input_sanitization_and_formatting(self):
        store = HighscoreStore(self.path)
        self.assertIsNone(store.add_entry('solitaire', '   ', {'time': 10}))

        entry = store.add_entry('arcade', 'A\nB', {'score': 100, 'flag': True, 'bad': float('nan')})
        self.assertIsNotNone(entry)
        self.assertEqual(entry.name, 'A B')
        self.assertEqual(entry.stats, {'score': 100})

        spec = StatSpec('time', 'Time', formatter=GameTimer.format_seconds)
        self.assertEqual(spec.format(70), '01:10')
        self.assertEqual(spec.format(None), '-')


class TestHighscoreScreen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = HighscoreStore(Path(self.tmp.name) / 'highscores.dat')
        self.tabs = [
            HighscoreGameTab('g1', 'Game One', (StatSpec('time', 'Time'), StatSpec('moves', 'Moves'))),
            HighscoreGameTab('g2', 'Game Two', (StatSpec('score', 'Score', reverse=True),)),
        ]
        self.closed = False

    def tearDown(self):
        self.tmp.cleanup()

    def _close(self):
        self.closed = True

    def test_keyboard_navigation_and_sort_cycling(self):
        screen = HighscoreScreen(self.tabs, self.store, on_close=self._close)
        self.assertEqual(screen.current_game.id, 'g1')
        self.assertEqual(screen.active_sort_spec.key, 'time')

        trigger_key(screen.kb, 'right')
        self.assertEqual(screen.current_game.id, 'g2')

        trigger_key(screen.kb, 'left')
        self.assertEqual(screen.current_game.id, 'g1')

        trigger_key(screen.kb, 's')
        self.assertEqual(screen.active_sort_spec.key, 'moves')

        trigger_key(screen.kb, 'escape')
        self.assertTrue(self.closed)

    def test_mouse_sort_and_tab_arrows(self):
        self.store.add_entry('g1', 'Player', {'time': 50, 'moves': 20})
        screen = HighscoreScreen(self.tabs, self.store, on_close=self._close)

        self.assertTrue(_click_text(screen, 'Moves'))
        self.assertEqual(screen.active_sort_spec.key, 'moves')

        self.assertTrue(_click_text(screen, '▶'))
        self.assertEqual(screen.current_game.id, 'g2')


class TestHighscoreFlowIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'highscores.dat'
        self.engine = GameEngine(
            [
                GameSpec('solitaire', 'Solitaire (Klondike)', SolitaireGame, '1'),
                GameSpec('second', 'Second Game', SolitaireGame, '2'),
            ],
            highscore_path=self.path,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _win_solitaire(self, moves: int) -> str:
        self.engine.start_game('solitaire')
        self.engine.game.board.moves = moves
        self.engine.game.board.is_won = lambda: True
        return self.engine.render(color=False)

    def test_menu_opens_highscores_via_key_and_mouse(self):
        self.engine.menu.select_next()
        trigger_key(self.engine.menu.kb, 'h')
        self.assertTrue(self.engine.is_highscore)
        self.assertEqual(self.engine.highscore_screen.current_game.id, 'second')
        self.assertIn('No highscores yet.', self.engine.render(color=False))

        trigger_key(self.engine.highscore_screen.kb, 'b')
        self.assertFalse(self.engine.is_highscore)

        self.assertTrue(_click_text(self.engine.menu, '[h] Highscores'))
        self.assertTrue(self.engine.is_highscore)

    def test_win_save_sort_and_close_flow(self):
        win_view = self._win_solitaire(moves=55)
        self.assertIn('Moves: 55', win_view)
        self.assertIn('Enter your name:', win_view)

        # hotkeys like 'q' and 'm' are accepted as text while entering name
        for ch in 'Quit':
            trigger_key(self.engine.win_screen.kb, Keys.Any, event=MagicMock(data=ch))
        trigger_key(self.engine.win_screen.kb, 'c-m')
        self.assertIn('Highscore saved for Quit!', self.engine.render(color=False))

        trigger_key(self.engine.win_screen.kb, 'h')
        self.assertIn('Quit', self.engine.render(color=False))
        self.assertIn('Time ▲', self.engine.render(color=False))

        trigger_key(self.engine.highscore_screen.kb, 's')
        self.assertIn('Moves ▲', self.engine.render(color=False))

        trigger_key(self.engine.highscore_screen.kb, 'escape')
        self.assertEqual(self.engine.active_view, self.engine.win_screen)

    def test_win_skipping_name_does_not_save(self):
        self._win_solitaire(moves=20)
        self.assertTrue(self.engine.win_screen.is_entering_name)

        trigger_key(self.engine.win_screen.kb, 'escape')
        self.assertFalse(self.engine.win_screen.is_entering_name)
        self.assertEqual(self.engine.highscore_store.get_entries('solitaire'), [])
        self.assertIn('[r] Play Again', self.engine.render(color=False))
