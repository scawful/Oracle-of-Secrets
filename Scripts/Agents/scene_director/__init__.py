"""Scene director: drive Link inside one room from a scene file.

Modules:
  pathfind   A* over the live underworld collision map (offline, no emulator).
  scenefile  JSON scene loader and the RAM expression evaluator (offline).
  detectors  Deterministic OAM/palette/camera/movement anomaly detectors.
  promo      Promo staging, safe area, and foe tracking (offline).
  runner     Private Mesen session that executes a scene (needs Mesen2 OOS),
             integrated with Scripts/QA/{item_actions,cpu_profiler,video_pixel_inspector}.
"""
