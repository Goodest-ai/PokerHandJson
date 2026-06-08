"""Pydantic models for the per-hand JSON output. See SCHEMA.md for the field
contract, especially the `amount` convention and pot/rake accounting."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class PlayerAction(BaseModel):
    seat: str
    position: Optional[str] = None
    action: str                       # post_sb|post_bb|post_ante|fold|check|call|bet|raise
    amount: float = 0.0               # incremental chips committed by THIS action
    to: Optional[float] = None        # total street bet level after the action
    all_in: bool = False
    inferred: bool = False            # forced by the rules, not directly observed


class Street(BaseModel):
    name: str
    board: list[str] = Field(default_factory=list)   # NEW cards this street
    actions: list[PlayerAction] = Field(default_factory=list)
    pot_after: Optional[float] = None                # cumulative matched pot, non-decreasing


class Player(BaseModel):
    seat: str
    name: str = ""
    position: Optional[str] = None
    starting_stack: Optional[float] = None
    end_stack: Optional[float] = None
    is_hero: bool = False
    hole_cards: Optional[list[str]] = None
    stack_conf: float = 0.0


class Pot(BaseModel):
    amount: float
    eligible: list[str] = Field(default_factory=list)


class ShowdownEntry(BaseModel):
    seat: str
    position: Optional[str] = None
    cards: Optional[list[str]] = None
    result: Optional[str] = None      # win|lose
    amount: float = 0.0               # GROSS chips awarded to this seat


class Stakes(BaseModel):
    sb: float
    bb: float
    ante: float = 0.0
    currency: str = "chips"


class Bounty(BaseModel):
    active: bool = False
    type: Optional[str] = None        # e.g. "72o"
    value_bb: Optional[float] = None
    holder_seat: Optional[str] = None
    collected: bool = False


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
    pot: Optional[float] = None              # total matched chips (pre-rake)
    rake: Optional[float] = None             # derived, not hardcoded; null if unknown
    uncalled_returned: float = 0.0
    hero_net: Optional[float] = None         # from action accounting
    hero_net_stack: Optional[float] = None   # cross-check from stack deltas


class CardRead(BaseModel):
    card: str
    conf: float


class Confidence(BaseModel):
    hand_level: float = 0.0
    hero_cards: list[CardRead] = Field(default_factory=list)
    board: list[CardRead] = Field(default_factory=list)
    stacks: dict[str, float] = Field(default_factory=dict)
    min_card_conf: float = 0.0
    min_stack_conf: float = 0.0


class ValidationChecks(BaseModel):
    actions_complete: bool = False
    actions_ordered: bool = False
    no_double_act: bool = False
    position_consistent: bool = False        # positions match button_seat deterministically
    board_concat_consistent: bool = False    # per-street boards concatenate to final board
    streets_well_formed: bool = False
    pot_reconciles: bool = False
    hero_net_reconciles: bool = False
    hero_cards_present: bool = False
    min_card_conf_ok: bool = False


class Validation(BaseModel):
    gradeable: bool = False
    checks: ValidationChecks = Field(default_factory=ValidationChecks)
    failures: list[str] = Field(default_factory=list)


class Hand(BaseModel):
    hand_id: str
    source: Source
    game: Game
    table_id: Optional[str] = None
    is_bomb_pot: bool = False
    button_seat: Optional[str] = None
    hero: dict = Field(default_factory=dict)
    players: list[Player] = Field(default_factory=list)
    board: list[str] = Field(default_factory=list)
    streets: list[Street] = Field(default_factory=list)
    pots: list[Pot] = Field(default_factory=list)
    showdown: list[ShowdownEntry] = Field(default_factory=list)
    result: Result = Field(default_factory=lambda: Result())
    bounty: Bounty = Field(default_factory=Bounty)
    confidence: Confidence = Field(default_factory=Confidence)
    validation: Validation = Field(default_factory=Validation)
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
