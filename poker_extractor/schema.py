"""Pydantic models for the per-hand JSON output (rich detail)."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class PlayerAction(BaseModel):
    seat: str
    position: Optional[str] = None
    action: str                      # post_sb|post_bb|post_ante|fold|check|call|bet|raise|allin
    amount: float = 0.0              # chips added by this action
    to: Optional[float] = None       # total street bet level after a bet/raise
    all_in: bool = False


class Street(BaseModel):
    name: str                        # preflop|flop|turn|river
    board: list[str] = Field(default_factory=list)   # NEW cards shown this street
    actions: list[PlayerAction] = Field(default_factory=list)
    pot_after: Optional[float] = None


class Player(BaseModel):
    seat: str
    name: str = ""
    position: Optional[str] = None
    starting_stack: Optional[float] = None
    is_hero: bool = False
    hole_cards: Optional[list[str]] = None   # hero always; villains only if shown


class ShowdownEntry(BaseModel):
    seat: str
    position: Optional[str] = None
    cards: Optional[list[str]] = None
    result: Optional[str] = None     # win|lose|tie
    amount: float = 0.0


class Stakes(BaseModel):
    sb: float
    bb: float
    ante: float = 0.0
    currency: str = "chips"


class Game(BaseModel):
    variant: str = "NLHE"
    format: str = "cash"
    max_seats: int = 7
    stakes: Stakes


class Source(BaseModel):
    site: str = "PPPoker"
    video: str = ""
    video_offset_sec: float = 0.0


class Result(BaseModel):
    pot: Optional[float] = None
    rake: float = 0.0
    hero_net: Optional[float] = None


class Hand(BaseModel):
    hand_id: str
    source: Source
    game: Game
    table_id: Optional[str] = None
    is_bomb_pot: bool = False
    button_seat: Optional[str] = None
    hero: dict = Field(default_factory=dict)   # {seat, position, hole_cards}
    players: list[Player] = Field(default_factory=list)
    board: list[str] = Field(default_factory=list)
    streets: list[Street] = Field(default_factory=list)
    showdown: list[ShowdownEntry] = Field(default_factory=list)
    result: Result = Field(default_factory=lambda: Result())
    confidence: float = 1.0
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
