# Wayward and Fishing Village trainers

The editable BPS updates the shared project from SHA-256 `bffc2a7dd97ac9f0280aaa1578c82568112b17a56c977130f26208667ef0ae12` to `419db3ae3e71077956ce1b0fbdcbcdc6be02d503b5f0ef95821488fc1d96006e`.

Use overworld sprite `$87` in phases 1 and 2. Swiftblade stands on Wayward’s plaza lawn at parent `$23 (30,21)`. Waveblade stands on the east Fishing Village lawn at parent `$A0 (39,14)`, physical page `$A1 (7,14)`.

The 118 Fishing Village cells come from the approved west fish-house move in the Act II saved editable `87683d19de85557327da9886db029db80e2585192e7df9b3d2a3232f2e1cdb16`. The two door cells lead to entrance `$47`, room `$0106`. The expanded entrance table in the saved project matches the former Run table with its house coordinate updated. The regional artwork uses the existing resident terrain compiler to pack the authored colors and animation alongside the surrounding shore. Collision stays in the page-local Tile16 definitions.

Apply the BPS to a copy of the matching **editable**. The normal Yaze Build uses the saved roster, artwork and local master actor implementation.
