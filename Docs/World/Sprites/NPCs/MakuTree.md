# Maku Tree

[`maku_tree.asm`](../../../../Sprites/NPCs/maku_tree.asm) implements two Maku Trees under sprite ID `$9E`. The Old Maku Tree gives the Kalyxo briefing near the Hall of Secrets. Girl Maku appears outdoors on Abyss area `$5A`, with her body drawn in background tiles and her face drawn as a sprite.

## Old Maku Tree

| Action | Behavior |
| --- | --- |
| `$00` | Reads bit `$01` of `MakuTreeQuest` and selects the first briefing or return dialogue. |
| `$01` | When Link comes close, shows message `$0020`, marks the meeting, sets MapIcon `$01` for Mushroom Grotto, and sets the Hall of Secrets spawn bit `$02` in `$7EF3D6`. Then advances directly to action `$03`. |
| `$02` | Routes the legacy post-briefing action through the quest-state handler. |
| `$03` | Chooses a return message by essence count and updates the map icon when Link talks. With all eight essences, offers Maku Seed dialogue `$01BC` once and sets the Seed quest bit, which opens the Fortress of Secrets. |

Link retains his current and maximum health through the first briefing. The D1 entrance debug fixture starts with three full hearts. Later dungeon entrance fixtures estimate one additional heart per prior boss.

## Girl Maku Tree

The `$5A` branch checks collision against the tree’s full footprint. Pressing A at the perimeter shows message `$0233`. The two Maku Trees use separate interaction paths.
