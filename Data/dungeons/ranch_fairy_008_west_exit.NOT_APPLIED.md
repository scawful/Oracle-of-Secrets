# Room $008 west-exit plan: NOT APPLIED on live

- `ranch_fairy_008_west_exit.plan.json` (landed in f439e5063) was written to live by the
  agy-discord-beta-planner batch (3b12f893 -> f05e94ee, 2026-12-14 20:31Z), then reverted
  for Room $008 only (f05e94ee -> b5ddd19f, 20:43Z) on a Justin ruling of 15:38 EST.
- Live editable from c1ae5a8d onward holds the ORIGINAL $008 objects. Do not re-run this
  plan; a redo needs a new plan that answers Justin's objection.
- The OW $36 0xEB fix and the Overworld_ResolveRanchFieldsHole code from the same commit
  stay (Justin "Yes, I OK'd it", 20:40Z).
- `Tests/test_ranch_fairy_008_exit.py` compiled cases
  (`test_room_008_colmapb_opens_16px_lane_into_east_door_85`) will fail on a cartridge built
  from the current live editable. That is expected while the plan is not applied.
- Rollback of the revert: `yazeproj/backups/pre-room008-revert-f05e94ee-20261214/rom`.
