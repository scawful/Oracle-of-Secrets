"""Scene director: drive Link inside one room from a scene file.

Modules:
  pathfind   A* over the live underworld collision map (offline, no emulator).
  ow_pathfind  Overworld (module 9) tile router over the live map16 buffer and the
             build's Tile16/Tile8 tables; edge crossing and diagonal smoothing
             (offline core; shared with Tests/native/magic_bean_network_proof.py).
  scenefile  JSON scene loader and the RAM expression evaluator (offline).
  detectors  Deterministic OAM/palette/camera/movement anomaly detectors.
  promo      Promo staging, safe area, and foe tracking (offline).
  runner     Private Mesen session that executes a scene (needs Mesen2 OOS),
             integrated with Scripts/QA/{item_actions,cpu_profiler,video_pixel_inspector}.
"""
