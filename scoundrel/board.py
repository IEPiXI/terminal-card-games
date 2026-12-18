from collections.abc import Callable

from termcolor import colored

from core.board import SelectableBoard
from core.card import Card, Rank, Suit
from core.hud import HUDItem, format_stat_row
from core.timer import GameTimer
from scoundrel.pile import ScoundrelPile, card_value, is_monster, is_potion, is_weapon


def _hp_color(hp: int) -> str:
    """Return status color for a health value."""
    return 'green' if hp > 10 else ('yellow' if hp > 5 else 'red')


def _dmg_color(damage: int, remaining_hp: int) -> str:
    """Return status color for a combat damage preview."""
    if damage == 0:
        return 'green'
    return _hp_color(remaining_hp) if remaining_hp <= 10 else 'yellow'


def _card_tag(card: Card) -> str:
    """Return compact rank+suit string (e.g. 'Q♠', '7♦')."""
    return f'{card.rank}{card.suit.value}'


class Board(SelectableBoard):
    """Scoundrel board implementation."""

    MAX_HEALTH: int = 20
    ROOM_SIZE: int = 4
    CARDS_PER_TURN: int = 3
    DUNGEON_COL: int = 0
    ROOM_START_COL: int = 2
    DISCARD_COL: int = 7
    WEAPON_COL: int = 2

    timer: GameTimer

    def reset(self):
        """Reset the Scoundrel board to a newly shuffled 44-card dungeon."""
        super().reset()
        deck: list[Card] = [
            Card(rank, suit, face_up=False)
            for suit in Suit
            for rank in Rank
            if not (suit in (Suit.DIAMOND, Suit.HEART) and rank in (Rank.ACE, Rank.JACK, Rank.QUEEN, Rank.KING))
        ]
        self.dungeon_pile = ScoundrelPile(deck)
        self.dungeon_pile.shuffle()

        self.room: list[ScoundrelPile] = [ScoundrelPile([]) for _ in range(self.ROOM_SIZE)]
        self.discard_pile = ScoundrelPile([])
        self.weapon_pile = ScoundrelPile([], stretched=True)

        self.health: int = self.MAX_HEALTH
        self.avoided_last_turn: bool = False
        self.potion_used_this_turn: bool = False
        self.cards_taken_this_turn: int = 0
        self._last_potion_value: int = 0
        self._last_top_col: int = self.ROOM_START_COL
        self.timer = GameTimer()

        self.board: list[list[ScoundrelPile]] = [
            [
                self.dungeon_pile,
                ScoundrelPile(None),
                *self.room,
                ScoundrelPile(None),
                self.discard_pile,
            ],
            [
                ScoundrelPile(None),
                ScoundrelPile(None),
                self.weapon_pile,
                *(ScoundrelPile(None) for _ in range(5)),
            ],
        ]

        self.deal_room()
        self.current_selection = (0, self.ROOM_START_COL)
        self.current_pile.select()

    # --- properties & game state ---

    @property
    def room_card_count(self) -> int:
        """Return the number of cards currently face-up in the Room."""
        return sum(len(p) for p in self.room)

    @property
    def equipped_weapon(self) -> Card | None:
        """Return currently equipped weapon card, or None."""
        return self.weapon_pile.get_weapon_card()

    @property
    def slain_monsters(self) -> list[Card]:
        """Return list of monsters slain by the currently equipped weapon."""
        return self.weapon_pile.get_slain_monsters()

    def is_lost(self) -> bool:
        """True if the player's health has dropped to 0."""
        lost = self.health <= 0
        if lost:
            self.timer.stop()
        return lost

    def is_won(self) -> bool:
        """True if the player survived all cards in the Dungeon and Room."""
        won = self.health > 0 and self.dungeon_pile.is_empty() and self.room_card_count == 0
        if won:
            self.timer.stop()
        return won

    def is_game_over(self) -> bool:
        """True if the game has ended in either victory or defeat."""
        return self.is_won() or self.is_lost()

    def get_hud_items(self) -> list[HUDItem]:
        """Return live Scoundrel stats (or final Time/Score once finished) for the HUD."""
        won = self.is_won()
        if won or self.is_lost():
            return [HUDItem('Time', self.timer), HUDItem('Score', self.get_score(), color='green' if won else 'red')]
        return [
            HUDItem('Time', self.timer),
            HUDItem('Health', f'♥ {self.health}/{self.MAX_HEALTH}', color=_hp_color(self.health)),
            HUDItem('Dungeon', len(self.dungeon_pile)),
        ]

    def get_header_lines(self) -> list[str]:
        """Render the HUD box followed by aligned column labels above Row 0."""
        header = super().get_header_lines()
        side_width = ScoundrelPile.WIDTH * 2
        room_labels = ''.join(f'[{i + 1}]'.center(ScoundrelPile.WIDTH) for i in range(self.ROOM_SIZE))
        return [*header, f'{"Dungeon":<{side_width}}{room_labels}{"Discard":>{side_width}}']

    def get_stats(self) -> dict[str, int | float]:
        """Return raw Scoundrel score and elapsed time (in seconds) for highscores."""
        return {'score': self.get_score(), 'time': self.timer.elapsed_seconds}

    def get_score(self) -> int:
        """
        Compute the official Scoundrel score:
        - If life reached 0: negative sum of all remaining monsters in the Dungeon (and Room).
        - If dungeon cleared: current health, plus last potion value if health is 20 and last card was a potion.
        """
        if self.is_lost():
            remaining = [*self.dungeon_pile.cards, *(c for p in self.room for c in p.cards)]
            monster_total = sum(card_value(c) for c in remaining if is_monster(c))
            return self.health - monster_total
        if self.is_won() and self.health == self.MAX_HEALTH:
            return self.health + self._last_potion_value
        return self.health

    # --- room & turn progression ---

    def deal_room(self):
        """Fill empty Room slots from the top of the Dungeon up to 4 cards."""
        for pile in self.room:
            if pile.is_empty() and not self.dungeon_pile.is_empty():
                self.dungeon_pile.move_top_card_to_pile(pile, face_up=True)
            pile.reset_selection()
        self.dungeon_pile.reset_selection()

    def can_avoid_room(self) -> bool:
        """True if the player may avoid the current Room."""
        return (
            not self.is_game_over()
            and not self.avoided_last_turn
            and self.cards_taken_this_turn == 0
            and self.room_card_count == self.ROOM_SIZE
            and not self.dungeon_pile.is_empty()
        )

    def avoid_room(self) -> bool:
        """Scoop all 4 Room cards to the bottom of the Dungeon and deal a new Room."""
        if not self.can_avoid_room():
            return False
        self.deselect_from_pile()
        for pile in self.room:
            pile.move_top_card_to_bottom(self.dungeon_pile, face_up=False)
        self.avoided_last_turn = True
        self.deal_room()
        return True

    def _complete_card_action(self, source_pile: ScoundrelPile, potion_value: int = 0):
        """Update turn counters after resolving a Room card and deal next Room when turn ends."""
        self._last_potion_value = potion_value
        self.cards_taken_this_turn += 1
        source_pile.reset_selection()
        self.deselect_from_pile()

        if self.is_game_over():
            self.current_pile.deselect()
            return

        if self.cards_taken_this_turn >= self.CARDS_PER_TURN or (
            self.room_card_count <= 1 and not self.dungeon_pile.is_empty()
        ):
            self.cards_taken_this_turn = 0
            self.potion_used_this_turn = False
            self.avoided_last_turn = False
            self.deal_room()

        # if the cursor was on the card that was just resolved and it is now empty,
        # advance cursor to the next non-empty room card.
        if self.current_pile == source_pile and source_pile.is_empty():
            start_idx = self.room.index(source_pile)
            for offset in range(1, self.ROOM_SIZE):
                next_idx = (start_idx + offset) % self.ROOM_SIZE
                if not self.room[next_idx].is_empty():
                    self.navigate_to_coordinate(0, self.ROOM_START_COL + next_idx)
                    break

        self.current_pile.reset_selection()

    # --- card actions ---

    def _validate_room_pile(
        self,
        pile: ScoundrelPile | None = None,
        predicate: Callable[[Card], bool] | None = None,
    ) -> tuple[ScoundrelPile, Card] | None:
        """Return (room_pile, top_card) if `pile` (default: focused pile) is actionable and matches `predicate`."""
        target = self._focused_pile() if pile is None else pile
        if self.is_game_over() or target not in self.room or target.is_empty():
            return None
        card = target.get_top_card()
        if predicate and not predicate(card):
            return None
        return target, card

    def _focused_pile(self) -> ScoundrelPile:
        """Return the pile targeted by previews and action shortcuts."""
        if self.current_pile in self.room and not self.current_pile.is_empty():
            return self.current_pile
        return self.from_pile if self.from_pile is not None else self.current_pile

    def can_fight_with_weapon(self, card: Card | None) -> bool:
        """True if `card` is a Monster that can be slain with the currently equipped weapon."""
        return self.weapon_pile.can_slay_monster(card)

    def weapon_damage(self, card: Card) -> int:
        """Return net damage taken when fighting `card` with the currently equipped weapon."""
        return max(0, card_value(card) - self.weapon_pile.get_weapon_value())

    def equip_weapon(self, room_pile: ScoundrelPile | None = None) -> bool:
        """Equip a Diamond weapon from `room_pile` (default: focused pile), discarding the previous weapon stack."""
        target = self._validate_room_pile(room_pile, is_weapon)
        if target is None:
            return False
        source, _ = target

        self.weapon_pile.move_to_pile(self.discard_pile, face_up=False)
        source.move_top_card_to_pile(self.weapon_pile, face_up=True)
        self._complete_card_action(source)
        return True

    def use_potion(self, room_pile: ScoundrelPile | None = None) -> bool:
        """Consume a Heart potion from `room_pile` (default: focused pile; max 1 per turn, 20 HP) and discard it."""
        target = self._validate_room_pile(room_pile, is_potion)
        if target is None:
            return False
        source, card = target

        potion_value = 0
        if not self.potion_used_this_turn:
            potion_value = card_value(card)
            self.health = min(self.MAX_HEALTH, self.health + potion_value)
            self.potion_used_this_turn = True

        source.move_top_card_to_pile(self.discard_pile, face_up=False)
        self._complete_card_action(source, potion_value=potion_value)
        return True

    def fight_monster(self, room_pile: ScoundrelPile | None = None, use_weapon: bool = False) -> bool:
        """Fight a Club/Spade monster from `room_pile` (default: focused pile) with weapon or barehanded."""
        target = self._validate_room_pile(room_pile, is_monster)
        if target is None:
            return False
        source, card = target

        if use_weapon and not self.can_fight_with_weapon(card):
            return False

        damage = self.weapon_damage(card) if use_weapon else card_value(card)
        self.health = max(0, self.health - damage)
        dest = self.weapon_pile if use_weapon else self.discard_pile
        source.move_top_card_to_pile(dest, face_up=use_weapon)

        self._complete_card_action(source)
        return True

    # --- high-level interaction & pile moves ---

    def can_move_to(self, to_pile: ScoundrelPile) -> bool:
        """True if the currently selected `from_pile` Room card can legally move to `to_pile`."""
        if self.is_game_over() or self.from_pile is None or self.from_pile.is_empty():
            return False
        card = self.from_pile.get_top_card()
        if is_weapon(card):
            return to_pile == self.weapon_pile
        if is_potion(card):
            return to_pile == self.discard_pile
        if is_monster(card):
            return to_pile == self.discard_pile or (to_pile == self.weapon_pile and self.can_fight_with_weapon(card))
        return False

    def _execute_move(self, from_pile: ScoundrelPile, to_pile: ScoundrelPile):
        """Resolve moving the selected Room card onto `weapon_pile` or `discard_pile`."""
        card = from_pile.get_top_card()
        if to_pile == self.weapon_pile:
            if is_weapon(card):
                self.equip_weapon(from_pile)
            else:
                self.fight_monster(from_pile, use_weapon=True)
        elif to_pile == self.discard_pile:
            if is_potion(card):
                self.use_potion(from_pile)
            else:
                self.fight_monster(from_pile, use_weapon=False)

    def auto_resolve_card(self, pile: ScoundrelPile | None = None) -> bool:
        """Automatically resolve a Room card (equip weapon, drink potion, or fight with weapon if possible)."""
        target = self._validate_room_pile(pile)
        if target is None:
            return False
        source, card = target
        if is_weapon(card):
            return self.equip_weapon(source)
        if is_potion(card):
            return self.use_potion(source)
        return is_monster(card) and self.fight_monster(source, use_weapon=self.can_fight_with_weapon(card))

    def choose_pile(self):
        """Handle selecting, deselecting, avoiding the Room, and moving Room cards."""
        if self.is_game_over():
            return
        to_pile = self.current_pile

        if to_pile == self.dungeon_pile:
            self.deselect_from_pile()
            self.avoid_room()
            return

        if self.from_pile == to_pile:
            self.deselect_from_pile()
            return

        if self.from_pile is None:
            if to_pile in self.room and not to_pile.is_empty():
                if not to_pile.is_selected:
                    to_pile.select()
                self.from_pile = to_pile
            return

        if self.can_move_to(to_pile):
            self._execute_move(self.from_pile, to_pile)

    # --- navigation & selection hooks ---

    def navigate_board(self, direction: str):
        """Navigate cleanly between Row 0 piles and the single Weapon pile on Row 1."""
        row, col = self.current_selection
        if direction in ('up', 'down'):
            if row == 0:
                self._move_cursor(1, self.WEAPON_COL)
            else:
                target_col = self._last_top_col if self.is_navigable(0, self._last_top_col) else self.ROOM_START_COL
                self._move_cursor(0, target_col)
            return
        super().navigate_board(direction)

    def _on_leave(self, row: int, col: int):
        if row == 0:
            self._last_top_col = col
        super()._on_leave(row, col)

    def _on_enter(self, row: int, col: int):
        if not self.is_game_over():
            super()._on_enter(row, col)

    # --- rendering ---

    def _build_room_target_line(self, pile: ScoundrelPile, force_bare: bool = False) -> str:
        """Return a concise action/forecast line for a Room card."""
        if pile.is_empty():
            return ''
        card = pile.get_top_card()
        tag = _card_tag(card)

        if is_weapon(card):
            replace = f' (replaces {_card_tag(self.equipped_weapon)})' if self.equipped_weapon else ''
            return f'{tag}: [Enter] Equip{replace}'

        if is_potion(card):
            if self.potion_used_this_turn:
                return f'{tag}: [Enter] Discard'
            val = card_value(card)
            final_card = self.dungeon_pile.is_empty() and self.room_card_count == 1
            heal = min(val, self.MAX_HEALTH - self.health)
            new_hp = self.health + heal
            if final_card and new_hp == self.MAX_HEALTH:
                bonus = colored(f'+{val} bonus', 'green')
                return f'{tag}: [Enter] {bonus} (score {new_hp + val})'
            heal_str = colored(f'+{heal}', 'green' if heal > 0 else 'dark_grey')
            return f'{tag}: [Enter] Heal {heal_str} (♥{new_hp})'

        m_val = card_value(card)
        bare_hp = max(0, self.health - m_val)
        bare_dmg = colored(f'-{m_val}', _dmg_color(m_val, bare_hp))
        if self.can_fight_with_weapon(card) and not force_bare:
            w_dmg = self.weapon_damage(card)
            w_hp = max(0, self.health - w_dmg)
            w_str = colored(f'-{w_dmg}' if w_dmg else '0', _dmg_color(w_dmg, w_hp))
            return f'{tag}: [Enter] Weapon {w_str} (♥{w_hp})  [b] Bare {bare_dmg}'
        bare_line = f'{tag}: [Enter] Bare {bare_dmg} (♥{bare_hp})'
        if not force_bare and self.equipped_weapon is not None:
            cap = self.weapon_pile.get_max_monster_value()
            return f'{bare_line} {colored(f"· wpn ≤{cap}", "dark_grey")}'
        return bare_line

    def _build_target_line(self) -> str:
        """Return a single concise action/forecast line for the active pile or card."""
        cp = self.current_pile
        if cp == self.dungeon_pile or (cp in (self.weapon_pile, self.discard_pile) and not self.can_move_to(cp)):
            target = cp
        else:
            target = self._focused_pile()
        if target in self.room:
            return self._build_room_target_line(target, force_bare=(cp == self.discard_pile))

        if target == self.dungeon_pile:
            if self.can_avoid_room():
                return colored('Dungeon: [Enter] Put room on bottom', 'cyan')
            if self.dungeon_pile.is_empty():
                reason = 'empty'
            elif self.avoided_last_turn:
                reason = 'avoided last turn'
            elif self.cards_taken_this_turn > 0:
                reason = 'mid-turn'
            else:
                reason = 'room incomplete'
            return colored(f"Dungeon: Can't avoid ({reason})", 'dark_grey')

        if target == self.weapon_pile:
            if self.equipped_weapon:
                slain = self.slain_monsters
                if not slain:
                    return 'Weapon: ready (any monster)'
                cap = self.weapon_pile.get_max_monster_value()
                slain_str = ', '.join(_card_tag(c) for c in slain[-4:])
                if len(slain) > 4:
                    slain_str = f'…{slain_str}'
                return f'Weapon limit: ≤{cap} (slain: {slain_str})'
            return colored('No weapon equipped', 'dark_grey')

        if target == self.discard_pile:
            n = len(self.discard_pile)
            return f'Discard: {n} card{"" if n == 1 else "s"}'

        return ''

    def _build_hud_rows(self) -> list[list[str]]:
        """Render a minimal turn-status line and action line below the card grid."""
        if self.is_game_over():
            won = self.is_won()
            title = 'VICTORY! — You cleared the dungeon!' if won else 'GAME OVER — You fell in the dungeon!'
            color = 'green' if won else 'red'
            return [
                [colored(title, color, attrs=['bold'])],
                [colored('[r] Restart   [m] Menu', color)],
            ]

        rem_in_turn = max(0, min(self.CARDS_PER_TURN - self.cards_taken_this_turn, self.room_card_count))
        status_items = [HUDItem('', f'Pick {rem_in_turn}')]
        if self.can_avoid_room():
            status_items.append(HUDItem('', '[v] Avoid room', color='cyan'))
        elif self.potion_used_this_turn:
            status_items.append(HUDItem('', 'Potion used', color='dark_grey'))

        return [
            [format_stat_row(status_items, self.get_width())],
            [self._build_target_line()],
        ]

    def get_print_string(self) -> list[list[str]]:
        """Render all board rows with a Weapon label and the concise Scoundrel status footer."""
        header = self.get_header_lines()
        grid = [[line] for line in header]
        for row in self.board:
            grid.extend(self._build_grid(row))
        w = ScoundrelPile.WIDTH
        label_row = len(header) + self.get_row_height(0) + 1
        label = 'Weapon:'.rjust(w * 2 - 1) + ' '
        grid[label_row][0], grid[label_row][1] = label[:w], label[w:]
        return [*grid, *self._build_hud_rows()]
