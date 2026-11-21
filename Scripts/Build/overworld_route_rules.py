"""Conservative contact rules for Oracle's overworld route preflight."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteState:
    """Form and abilities at the start of a route leg."""

    form: str
    lift_level: int
    hammer: bool
    flippers: bool


# Bank $07 overworld dispatch ($07DA2A). Only ordinary floor, grass, and
# diggable ground qualify as clear without exercising movement or an item.
FLOOR_TYPES = frozenset({
    0x00, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17,
    0x21, 0x23, 0x24, 0x25, 0x38, 0x39, 0x3A, 0x3B, 0x3C,
    0x40, 0x41, 0x45, 0x47, 0x48, 0x49, 0x4A,
})
SOLID_TYPES = frozenset({0x01, 0x02, 0x03, 0x26, 0x43})
MINISH_PLATFORM_TYPES = frozenset({0x00, 0x48, 0x65})

# TileBehavior_Liftable's ID table ($07DE70) and LiftableGloveLevels
# ($07D375). A sign ($54) also sets the lift bit, but has a separate read
# branch and Oracle-specific destructive handling. It stays unresolved.
LIFT_LEVELS = {0x50: 0, 0x51: 0, 0x52: 1, 0x53: 2, 0x55: 1, 0x56: 2}
LIFT_LEVEL_NAMES = ("a bare lift", "the Power Glove", "Titan's Mitt")
SWIMMERS = frozenset({"zora", "korl"})
DIRECTION_ALIASES = {"up": "north", "down": "south", "left": "west", "right": "east"}
LEDGE_DIRECTIONS = {
    0x28: frozenset({"north"}),
    0x29: frozenset({"south"}),
    0x2A: frozenset({"west", "east"}),
    0x2B: frozenset({"west", "east"}),
}
CARDINAL_DIRECTIONS = frozenset({"north", "south", "west", "east"})


def assess_contact(
    tile_type: int, quadrants: tuple[int, ...], state: RouteState, direction: str
) -> tuple[str, str]:
    """Return the status and reason for one sampled overworld Tile8 contact.

    Quadrants are the four effective Tile8 types of its containing Tile16 in
    TL, TR, BL, BR order. Direction is the intended direction of traversal.
    Clear applies to this contact only. Any route that needs an action, a form
    change, or a landing must exercise that behavior with native input.
    """
    if len(quadrants) != 4 or tile_type not in quadrants:
        return "requires_native", "missing or inconsistent Tile16 contact data"

    form = state.form.lower()
    if tile_type in FLOOR_TYPES:
        return "clear", "ordinary ground"
    if tile_type in SOLID_TYPES:
        return "blocked", "solid contact"
    if tile_type == 0x20:
        if form in {"deku", "moosh"}:
            return "requires_native", "verify this form's jump or glide and its landing"
        return "blocked", "pit contact"

    if tile_type == 0x64:
        return "requires_native", "Minish portal may change form on contact"
    if tile_type == 0x65:
        # Masks/minish_form.asm checks form after the whole-Tile16 guard in
        # Masks/mask_routines.asm. The guard must agree with the runtime lookup.
        if any(quadrant not in MINISH_PLATFORM_TYPES for quadrant in quadrants):
            return "blocked", "mixed Minish Tile16 fails the all-quadrant guard"
        if form not in {"minish", "moosh"}:
            return "blocked", "Minish or Moosh form required"
        return "requires_native", "verify the Minish platform with this form and approach"

    if tile_type in LIFT_LEVELS:
        if form in {"minish", "bunny"}:
            return "blocked", "this form cannot lift the obstacle"
        required_level = LIFT_LEVELS[tile_type]
        requirement = LIFT_LEVEL_NAMES[required_level]
        if state.lift_level < required_level:
            return "blocked", f"lifting requires {requirement}"
        return "requires_native", f"verify removal with {requirement} and clearance afterward"
    if tile_type == 0x54:
        return "requires_native", "sign interaction and removal depend on placement and approach"
    if tile_type == 0x67:
        if not state.hammer:
            return "blocked", "raised peg requires the Hammer"
        # HandleItemTileAction_Overworld only hammers the matching Tile16
        # ($021B at $1BBDD1). A quadrant of type $67 alone cannot prove it.
        return "requires_native", "verify the Hammer hits the matching peg and opens the route"

    if tile_type in {0x09, 0x0A}:
        return "requires_native", "verify wading or ladder contact and the shoreline transition"
    if 0x6C <= tile_type <= 0x6F:
        if form not in SWIMMERS:
            return "blocked", "rough water requires Zora form or a mounted King of Red Lions"
        return "requires_native", "verify rough-water entry, direction, and an exit"
    if tile_type == 0x08 or 0x68 <= tile_type <= 0x6B:
        if form in {"deku", "moosh"}:
            return "requires_native", "verify this form's traversal and far-bank landing"
        if not state.flippers and form not in SWIMMERS:
            return "blocked", "deep water requires Flippers, Zora form, or a mounted King of Red Lions"
        return "requires_native", "verify entry into water, current, and a usable exit"

    if tile_type in LEDGE_DIRECTIONS:
        direction = DIRECTION_ALIASES.get(direction.lower(), direction.lower())
        ledge_directions = LEDGE_DIRECTIONS[tile_type]
        if direction in CARDINAL_DIRECTIONS and direction not in ledge_directions:
            allowed = " or ".join(sorted(ledge_directions))
            return "blocked", f"ledge can only jump {allowed}"
        return "requires_native", "verify the ledge's input side and landing"
    if 0x2C <= tile_type <= 0x2F:
        return "requires_native", "diagonal ledge needs the correct side probes and landing"

    return "requires_native", f"Tile8 ${tile_type:02X} needs a native contact check"
