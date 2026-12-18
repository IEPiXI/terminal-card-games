from __future__ import annotations

from core.card import Card
from core.pile import Pile


class SolitairePile(Pile):
    """
    Pile subclass with solitaire-specific behaviour:
    - Multi-card selection (select_count / selected_cards)
    - Tableau and foundation move validation
    - Terminal rendering with highlighted selected cards
    """

    def __init__(self, cards: list[Card] | None = None, stretched: bool = False):
        super().__init__(cards, stretched=stretched)
        self.select_count: int = 0

    # --- selection state ---

    def reset_selection(self):
        """Reset selection to the top card when selected, otherwise clear it."""
        super().reset_selection()
        self.select_count = len(self.selected_cards)

    def update_select_count(self, delta: int):
        visible_cards = self.get_visible_cards()
        if not visible_cards:
            self.select_count = 0
            self.selected_cards = []
            return
        n = len(visible_cards)
        if self.select_count <= 0:
            self.select_count = 1 if delta > 0 else n
        else:
            self.select_count = (self.select_count + delta - 1) % n + 1
        self.selected_cards = visible_cards[: self.select_count]

    def set_select_count(self, count: int) -> bool:
        """Select the top `count` visible cards if valid."""
        visible_cards = self.get_visible_cards()
        if 1 <= count <= len(visible_cards):
            self.select_count = count
            self.selected_cards = visible_cards[:count]
            return True
        return False

    def get_depth_at_index(self, card_idx: int | None) -> int | None:
        """Return depth from top of pile for the card at card_idx if face up."""
        if card_idx is not None and 0 <= card_idx < len(self.cards) and self.cards[card_idx].face_up:
            return len(self.cards) - card_idx
        return None

    def increase_select_count(self):
        self.update_select_count(1)

    def decrease_select_count(self):
        self.update_select_count(-1)

    # --- move validation ---

    def can_accept_tableau_card(self, card: Card | None) -> bool:
        """True if this tableau pile can accept card (descending rank, alternating color)."""
        if card is None:
            return False
        top = self.get_top_card()
        return card.is_predecessor_of(top) and card.is_opposite_color(top)

    def can_accept_foundation_card(self, card: Card | None) -> bool:
        """True if this foundation pile can accept card (ascending rank, same suit)."""
        if card is None:
            return False
        top = self.get_top_card()
        return card.is_successor_of(top) and card.is_same_suit(top)

    def is_valid_tableau_move(self, other: SolitairePile) -> bool:
        """Descending rank, alternating colour."""
        if not self.selected_cards:
            return False
        return other.can_accept_tableau_card(self.selected_cards[-1])

    def is_valid_foundation_move(self, other: SolitairePile) -> bool:
        """Ascending rank, same suit, single card only."""
        if len(self.selected_cards) != 1:
            return False
        return other.can_accept_foundation_card(self.get_top_card())

    def is_complete_foundation(self) -> bool:
        """True if pile contains 13 cards of the same suit in ascending order (Ace to King)."""
        if len(self.cards) != 13:
            return False
        suit = self.cards[0].suit
        return all(card.suit == suit and card.rank.value == i + 1 for i, card in enumerate(self.cards))

    # --- card movement ---

    def move_selected_cards_to_pile(self, pile: SolitairePile):
        """Move selected cards to another pile and reset selection."""
        for card in self.selected_cards[::-1]:
            self.move_card_to_pile(card, pile, face_up=True)
        self.reset_selection()
