"""Run the real shell orchestration on disposable source and assembler fixtures.

Source-contract/generator internals have their own suites. These tests exercise
exit propagation, provenance dispatch and cleanup without real ROMs or emulators.
"""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class BuildPipelineReceiptTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / '.context' / 'source with spaces'
        self.root.mkdir(parents=True)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(('OOS_', 'SKIP_', 'ASAR_', 'MESEN2_',
                                         'YAZE_PROJECT_'))}
        self.env.update(PYTHONDONTWRITEBYTECODE='1',
                        OOS_SKIP_WATER_TABLE_GEN='1', OOS_SKIP_WATER_FILL_TABLE_GEN='1',
                        OOS_SKIP_MENU_VALIDATE='1', OOS_SKIP_VERSION_STAMP='1',
                        OOS_BACKUP_ROOT=str(self.root / 'Roms/backups'))
        for name in ('build_rom.sh', 'build_checks.sh', 'z3ed_locator.sh', 'build_receipt.py',
                     'bank_headroom.py', 'generated_contract.py',
                     'verify_feature_flags.py', 'set_feature_flags.py', 'lyra_native_loaders.py',
                     'native_overworld_authoring_metadata.py'):
            self.copy(f'Scripts/Build/{name}')
        for name in ('generate_hooks_json.py', 'asm_source.py'):
            self.copy(f'Scripts/Generate/{name}')
        self.copy('Scripts/Validate/verify_hooks_json.py')
        self.write('Util/macros.asm', '!ENABLE_FIXTURE = 1\n')
        self.write('Config/feature_flags.asm', '!ENABLE_FIXTURE = 1\n')
        self.write('Config/module_flags.asm', '!DISABLE_OVERWORLD = 0\n')
        self.write('Oracle_main.asm', 'incsrc "Util/macros.asm"\n'
                   'incsrc "Config/feature_flags.asm"\norg $028000 ; @hook module=Core\nRTL\n')
        self.write('Roms/oos999.sfc', 'disposable fixture bytes')
        for name in ('sheet_overrides.py', 'menu_icon_overrides.py',
                     'dungeon_bg_overrides.py',
                     'validate_custom_collision_source.py',
                     'validate_expanded_message_source.py',
                     'generate_room_state_table.py'):
            self.write(f'Scripts/Generate/{name}', 'import os,sys\nsys.exit(int(os.getenv("FIXTURE_SOURCE_EXIT", "0")))\n')
        self.write('Scripts/Generate/generate_hack_manifest.py',
                   'import json,sys,pathlib\n'
                   'pathlib.Path(sys.argv[sys.argv.index("--output")+1]).write_text(json.dumps({"fixture":True,"argv":sys.argv[1:]}))\n')
        self.write('Scripts/Generate/export_symbols.py',
                   'import pathlib,sys\npathlib.Path(sys.argv[sys.argv.index("-o")+1]).write_text("fixture label")\n')
        self.write('Scripts/Generate/gen_wall_profiles.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Generate/sync_sprite_sets_night_p2_vram.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_zscream_overlap.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_bank_overlap.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_org_overlap.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_rom_pack_overlap.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_yaze_owned_writes.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_overlay_tile16.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_tile16_pins.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/check_vram_layout.py', 'import sys\nsys.exit(0)\n')
        # Required source/ROM guardrails build_rom.sh runs before assembly; each
        # has its own suite, so the receipt fixture stubs them as passing.
        for name in ('check_asm_hygiene.py', 'check_overworld_overlay_and_doors.py',
                     'check_sprite_vram_collisions.py', 'check_sprite_sheet_compat.py'):
            self.write(f'Scripts/Build/{name}', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Validate/check_window_sheet_claims.py', 'import sys\nsys.exit(0)\n')
        self.assembler = self.write('tools/fake-asar', f'#!{sys.executable}\n' + '''import json,hashlib,os,pathlib,sys
sys.exit(int(os.environ['FIXTURE_ASM_EXIT'])) if os.getenv('FIXTURE_ASM_EXIT') else None
rom=pathlib.Path(sys.argv[-1]); rom.write_bytes(rom.read_bytes()+b' assembled')
for bank in ('30','31','32'):
 print(f"Bank{bank} Free Space: {os.getenv('FIXTURE_BANK'+bank+'_FREE','4096')} bytes")
for arg in sys.argv:
 if arg.startswith('--symbols-path=') and not os.getenv('FIXTURE_OMIT_SYMBOLS'):
  pathlib.Path(arg.split('=',1)[1]).write_text('[labels]\\n2C:8000 Oracle_Fixture\\n')
 if arg.startswith('--emit=hooks:'):
  mode=os.getenv('FIXTURE_HOOKS_MODE','good')
  data=rom.read_bytes()
  record={'rom':{'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)},'hooks':[{'address':'0x028000','kind':'patch'}]}
  if mode=='stale': record['rom']['sha256']='0'*64
  if mode=='empty': record['hooks']=[]
  pathlib.Path(arg.split(':',1)[1]).write_text(json.dumps(record))
''')
        self.assembler.chmod(0o755)
        self.analyzer = self.write('tools/oracle_analyzer.py', '''import json,os,pathlib,sys
pathlib.Path('Roms/analyzer-args.json').write_text(json.dumps(sys.argv[1:]))
sys.exit(int(os.getenv('FIXTURE_ANALYSIS_EXIT','0')))
''')
        self.env['OOS_ANALYZER'] = str(self.analyzer)

    def write(self, name, content):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p

    def copy(self, name):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, p)

    def write_water_producer_fixture(self):
        """Strict current CLI shape; no game data or actual producer bypass."""
        self.write('Scripts/Rooms/d4_water_rooms.py', '''import argparse,json,os,pathlib,sys
p=argparse.ArgumentParser()
p.add_argument('--derive-saved',action='store_true',required=True)
p.add_argument('--root',type=pathlib.Path,required=True)
p.add_argument('--source',type=pathlib.Path,required=True)
p.add_argument('--output',type=pathlib.Path,required=True)
p.add_argument('--z3ed',required=True)
a=p.parse_args()
root=a.root.resolve();source=a.source.resolve();out=a.output.resolve()
assert root==pathlib.Path(__file__).resolve().parents[2]
assert source.is_file()
assert out==root/'Dungeons/generated'
(root/'Roms/water-producer-args.json').write_text(json.dumps(dict(argv=sys.argv[1:],source=str(source),output=str(out))))
names=['d4_water/25-low.bin','d4_water/25-high.bin','d4_water/25-low-collision.bin','d4_water/25-high-collision.bin','water_gate_runtime_tables.asm']
for index,name in enumerate(names,1):
 path=out/name;path.parent.mkdir(parents=True,exist_ok=True)
 path.write_bytes(('new coupled '+name).encode())
 if index==int(os.getenv('FIXTURE_PRODUCER_FAIL_AFTER','0')):
  sys.exit(9)
''')

    def build(self, *args):
        self.result = subprocess.run(['bash', str(self.root / 'Scripts/Build/build_rom.sh'),
                                      '999', str(self.assembler), *args],
                                     cwd=self.temp.name, env=self.env, capture_output=True, text=True)
        self.receipt = json.loads((self.root / 'Roms/oos999x.build.json').read_text())
        return self.result

    def check(self, name):
        return next(c for c in self.receipt['checks'] if c['name'] == name)

    def test_explicit_semantic_option_reaches_all_three_managed_stages(self):
        project = self.write('fixture.yaze', '[files]\ncode_folder=.\n')
        self.env['YAZE_PROJECT_FILE'] = str(project)
        self.write('Scripts/Build/authoring_bundle_build.py', 'import sys\nsys.exit(0)\n')
        self.write('Scripts/Build/lyra_native_loaders.py', """import json,pathlib,sys
args=sys.argv[1:]
assert '--experimental-page-tile16' in args
assert '--project-context' in args
root=pathlib.Path(__file__).resolve().parents[2]
with (root/'Roms/native-stage-args.jsonl').open('a') as out: out.write(json.dumps(args)+'\\n')
if '--constants' in args:
 p=pathlib.Path(args[args.index('--constants')+1]); p.parent.mkdir(parents=True,exist_ok=True);p.write_text('; fixture')
 (p.parent/'special_overworld_native_source.json').write_text('{}')
""")
        result = self.build('--experimental-page-tile16')
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((self.root/'Roms/hack_manifest.json').read_text())
        self.assertEqual(manifest['argv'].count('--experimental-page-tile16'), 1)
        calls = [json.loads(line) for line in (self.root/'Roms/native-stage-args.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 3)
        for mode, args in zip(('--constants', '--seal-compiled', '--compiled'), calls):
            self.assertIn(mode, args)
            self.assertIn('--experimental-page-tile16', args)
            self.assertEqual(args[args.index('--project-context')+1], str(project))

    def test_compile_records_fresh_identity_and_local_symbols(self):
        self.write('Roms/hooks.json', '{"stale":true}')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.check('source_sprite_sheets')['status'], 'passed')
        self.assertTrue(self.check('source_sprite_sheets')['required'])
        self.assertEqual(self.check('menu_icon_sheets')['status'], 'passed')
        self.assertTrue(self.check('menu_icon_sheets')['required'])
        self.assertEqual(self.check('dungeon_bg_sheets')['status'], 'passed')
        self.assertTrue(self.check('dungeon_bg_sheets')['required'])
        self.assertEqual(self.check('night_sprite_sets')['status'], 'passed')
        self.assertTrue(self.check('night_sprite_sets')['required'])
        self.assertEqual(self.check('native_overworld_constants')['status'], 'passed')
        self.assertEqual(self.check('native_overworld_preservation')['status'], 'passed')
        self.assertEqual(self.check('wall_kit_palette_ownership')['status'], 'passed')
        self.assertTrue(self.check('wall_kit_palette_ownership')['required'])
        self.assertEqual(self.receipt['state'], 'completed_with_gaps')
        self.assertEqual(self.check('smoke')['status'], 'unavailable')
        hooks = json.loads((self.root / 'Roms/hooks.json').read_text())
        self.assertEqual(hooks['rom']['sha256'], self.receipt['artifacts']['output_rom']['sha256'])
        argv = json.loads((self.root / 'Roms/analyzer-args.json').read_text())
        self.assertEqual(argv[argv.index('--sym')+1], str(self.root / 'Roms/oos999x.sym'))
        self.assertIn('pre_assembly', self.receipt['snapshots'])
        manifest = self.root / 'Roms/hack_manifest.json'
        self.assertNotIn('--experimental-page-tile16', json.loads(manifest.read_text())['argv'])
        self.assertEqual(Path(self.receipt['artifacts']['manifest']['path']),
                         manifest.resolve())
        self.assertEqual(self.receipt['artifacts']['manifest']['sha256'],
                         hashlib.sha256(manifest.read_bytes()).hexdigest())

    def test_redirected_manifest_keeps_policy_and_records_actual_output(self):
        policy = self.write('Roms/hack_manifest.json', 'saved editor policy')
        output = self.root / 'Roms/oos999x.manifest.json'
        self.env['OOS_MANIFEST_OUTPUT'] = str(output)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(policy.read_text(), 'saved editor policy')
        manifest = json.loads(output.read_text())
        self.assertEqual(manifest['argv'][manifest['argv'].index('--output') + 1],
                         str(output.resolve()))
        self.assertEqual(Path(self.receipt['artifacts']['manifest']['path']),
                         output.resolve())
        self.assertEqual(self.receipt['artifacts']['manifest']['sha256'],
                         hashlib.sha256(output.read_bytes()).hexdigest())

    def test_redirected_manifest_rollback_preserves_foreign_policy_update(self):
        policy = self.write('Roms/hack_manifest.json', 'saved editor policy')
        output = self.write('Roms/oos999x.manifest.json', 'previous compiled manifest')
        self.env.update(OOS_MANIFEST_OUTPUT=str(output), OOS_ANALYSIS_FATAL='1')
        self.analyzer.write_text('import pathlib,sys\n'
            'pathlib.Path("Roms/hack_manifest.json").write_text("foreign policy update")\n'
            'sys.exit(7)\n')
        result = self.build()
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(self.check('output_rollback')['status'], 'passed')
        self.assertEqual(output.read_text(), 'previous compiled manifest')
        self.assertEqual(policy.read_text(), 'foreign policy update')

    def test_manifest_override_refuses_foreign_paths_aliases_before_receipt(self):
        policy = self.write('Roms/hack_manifest.json', 'saved editor policy')
        foreign = self.write('Core/foreign.asm', '; retain foreign source\n')
        output = self.root / 'Roms/oos999x.manifest.json'
        receipt = self.root / 'Roms/oos999x.build.json'
        saved_inputs = {'project_alias': 'YAZE_PROJECT_FILE',
                        'native_receipt_alias': 'YAZE_NATIVE_SAVE_RECEIPT',
                        'native_context_alias': 'YAZE_NATIVE_SAVE_CONTEXT'}
        for kind in ('foreign', 'symlink', 'symlink_target', 'hardlink',
                     'receipt_alias', *saved_inputs):
            env = dict(self.env)
            if kind == 'foreign':
                env['OOS_MANIFEST_OUTPUT'] = str(policy)
            else:
                env['OOS_MANIFEST_OUTPUT'] = str(output)
                if kind == 'symlink':
                    output.symlink_to(policy)
                elif kind == 'symlink_target':
                    output.symlink_to(foreign)
                    env['OOS_MANIFEST_OUTPUT'] = str(foreign)
                elif kind == 'hardlink':
                    output.hardlink_to(policy)
                elif kind == 'receipt_alias':
                    env['OOS_BUILD_RECEIPT'] = str(output)
                else:
                    output.write_text('saved native input')
                    env[saved_inputs[kind]] = str(output)
            with self.subTest(kind=kind):
                result = subprocess.run(['bash', str(self.root / 'Scripts/Build/build_rom.sh'),
                    '999', str(self.assembler)], cwd=self.temp.name, env=env,
                    capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('OOS_MANIFEST_OUTPUT', result.stderr)
                self.assertFalse(receipt.exists())
                self.assertFalse((self.root / 'Roms/oos999x.sfc').exists())
                self.assertEqual(policy.read_text(), 'saved editor policy')
                self.assertEqual(foreign.read_text(), '; retain foreign source\n')
                if kind in saved_inputs:
                    self.assertEqual(output.read_text(), 'saved native input')
            if output.exists() or output.is_symlink():
                output.unlink()

    def test_source_sheet_guard_failure_preserves_previous_output(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        before = (self.root / 'Config/feature_flags.asm').read_bytes()
        self.env['FIXTURE_SOURCE_EXIT'] = '6'
        self.assertEqual(self.build('--disable', 'fixture').returncode, 6)
        self.assertEqual(self.check('source_sprite_sheets')['status'], 'failed')
        self.assertTrue(self.check('source_sprite_sheets')['required'])
        self.assertEqual(self.receipt['finish']['stage'], 'source_sprite_sheets')
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertEqual((self.root / 'Config/feature_flags.asm').read_bytes(), before)
        self.assertNotIn('output_rom', self.receipt['artifacts'])

    def test_yaze_build_uses_the_saved_project_rom(self):
        source = self.write('project with spaces/edited.sfc', 'saved project edit')
        self.env['YAZE_PROJECT_ROM'] = str(source)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(self.receipt['base_rom']['path']), source.resolve())
        self.assertEqual((self.root / 'Roms/oos999x.sfc').read_text(),
                         'saved project edit assembled')
        self.assertEqual(source.read_text(), 'saved project edit')

    def test_missing_yaze_project_rom_does_not_fall_back_to_repository_rom(self):
        self.env['YAZE_PROJECT_ROM'] = str(self.root / 'project/missing.sfc')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Base ROM not found', result.stderr + result.stdout)
        self.assertFalse((self.root / 'Roms/oos999x.sfc').exists())

    def test_explicit_base_cannot_disagree_with_active_yaze_project(self):
        source = self.write('project/edited.sfc', 'saved project edit')
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.env.update(YAZE_PROJECT_ROM=str(source),
                        OOS_BASE_ROM=str(self.root / 'Roms/oos999.sfc'))
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('does not match the active Yaze project ROM',
                      result.stderr + result.stdout)
        self.assertEqual(output.read_text(), 'previous candidate')

    def test_explicit_base_alias_of_yaze_project_rom_is_accepted(self):
        source = self.write('project/edited.sfc', 'saved project edit')
        alias = self.root / 'project/source-alias.sfc'
        alias.symlink_to(source)
        self.env.update(YAZE_PROJECT_ROM=str(source), OOS_BASE_ROM=str(alias))
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / 'Roms/oos999x.sfc').read_text(),
                         'saved project edit assembled')

    def test_external_cwd_preserves_relative_tool_base_and_manifest_paths(self):
        caller = Path(self.temp.name)
        self.assembler = self.assembler.relative_to(caller)
        self.env.update(
            OOS_BASE_ROM=str((self.root / 'Roms/oos999.sfc').relative_to(caller)),
            OOS_MANIFEST_ROOT='.context',
            OOS_ANALYZER=str(self.analyzer.relative_to(caller)),
        )
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((self.root / 'Roms/hack_manifest.json').read_text())
        argv = manifest['argv']
        self.assertEqual(argv[argv.index('--manifest-root') + 1],
                         str((caller / '.context').resolve()))
        self.assertEqual(Path(self.receipt['base_rom']['path']),
                         (self.root / 'Roms/oos999.sfc').resolve())
        self.assertTrue((self.root / 'Roms/oos999x.mlb').is_file())
        self.assertFalse((caller / 'Roms').exists())

    def test_external_cwd_writes_explicit_water_outputs_in_repository(self):
        self.env.update(OOS_SKIP_WATER_TABLE_GEN='0', OOS_SKIP_WATER_FILL_TABLE_GEN='0')
        self.write_water_producer_fixture()
        self.write('Scripts/Generate/generate_water_fill_table.py',
                       'import json,pathlib,sys\n'
                       'assert pathlib.Path(sys.argv[sys.argv.index("--rom")+1]).is_file()\n'
                       'out=pathlib.Path(sys.argv[sys.argv.index("--out-asm")+1])\n'
                       'out.parent.mkdir(parents=True,exist_ok=True)\n'
                       'out.write_text("; disposable water output\\n")\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        for output in ('water_gate_runtime_tables.asm', 'water_fill_table.asm',
                       'd4_water/25-low.bin', 'd4_water/25-high.bin',
                       'd4_water/25-low-collision.bin', 'd4_water/25-high-collision.bin'):
            self.assertTrue((self.root / 'Dungeons/generated' / output).is_file())
        args = json.loads((self.root/'Roms/water-producer-args.json').read_text())
        self.assertIn('--derive-saved', args['argv'])
        self.assertIn('--z3ed', args['argv'])
        self.assertEqual(Path(args['source']), (self.root/'Roms/oos999.sfc').resolve())
        self.assertEqual(Path(args['output']), (self.root/'Dungeons/generated').resolve())
        self.assertEqual(self.check('water_tables')['status'], 'passed')
        self.assertEqual(self.check('water_fill')['status'], 'passed')
        self.assertFalse((Path(self.temp.name) / 'Dungeons').exists())

    def test_missing_required_analyzer_fails(self):
        self.env.update(OOS_ANALYZER=str(self.root / 'absent.py'), OOS_ANALYSIS_FATAL='1')
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.check('analysis')['status'], 'unavailable')
        self.assertEqual(self.receipt['state'], 'failed')

    def test_required_menu_skip_does_not_pass(self):
        self.env['OOS_REQUIRE_CHECKS'] = 'menu'
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.check('menu')['status'], 'skipped')

    def test_missing_required_menu_tool_fails(self):
        self.env.update(OOS_SKIP_MENU_VALIDATE='0', OOS_Z3ED_BIN='/missing-z3ed-fixture')
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.check('menu')['status'], 'unavailable')

    def test_reload_without_endpoint_never_calls_client(self):
        self.write('Scripts/Mesen2/mesen2_client.py',
                   'from pathlib import Path\nPath("Roms/client-called").touch()\n')
        self.assertNotEqual(self.build('--reload', '--skip-tests').returncode, 0)
        self.assertEqual(self.check('reload')['status'], 'unavailable')
        self.assertFalse((self.root / 'Roms/client-called').exists())

    def test_reload_failed_identity_never_calls_client(self):
        self.write('Scripts/Mesen2/mesen2_client.py',
                   'from pathlib import Path\nPath("Roms/client-called").touch()\n')
        self.write('Scripts/Build/run_build_smoke.py', 'import sys\nprint("{}")\nsys.exit(1)\n')
        self.env['OOS_TEST_SOCKET'] = '/unused-fixture.sock'
        self.assertNotEqual(self.build('--reload', '--skip-tests').returncode, 0)
        self.assertEqual(self.check('reload_identity')['status'], 'failed')
        self.assertFalse((self.root / 'Roms/client-called').exists())

    def test_required_analysis_cannot_be_skipped(self):
        self.env.update(OOS_REQUIRE_CHECKS='analysis', SKIP_ANALYSIS='1')
        self.assertNotEqual(self.build().returncode, 0)
        self.assertTrue(self.check('analysis')['required'])

    def test_optional_analysis_failure_is_explicit_gap(self):
        self.env['FIXTURE_ANALYSIS_EXIT'] = '7'
        self.assertEqual(self.build().returncode, 0)
        self.assertEqual(self.check('analysis')['status'], 'failed')
        self.assertEqual(self.receipt['state'], 'completed_with_gaps')

    def test_required_smoke_without_endpoint_fails_without_discovery(self):
        self.env['OOS_REQUIRE_CHECKS'] = 'smoke'
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.check('smoke')['status'], 'unavailable')

    def test_required_smoke_skip_does_not_pass(self):
        self.env['OOS_TEST_REQUIRE_EMULATOR'] = '1'
        self.assertNotEqual(self.build('--skip-tests').returncode, 0)
        self.assertEqual(self.check('smoke')['status'], 'skipped')

    def test_actual_smoke_failure_fails_build(self):
        self.write('Scripts/Build/run_build_smoke.py', 'import sys\nsys.exit(7)\n')
        self.env['OOS_TEST_SOCKET'] = '/unused-fixture.sock'
        self.assertEqual(self.build().returncode, 7)
        self.assertEqual(self.check('smoke')['status'], 'failed')
        self.assertEqual(self.receipt['state'], 'failed')

    def test_bank_headroom_summary_is_recorded(self):
        self.env['FIXTURE_BANK30_FREE'] = '300'
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        check = self.check('bank_headroom')
        self.assertEqual(check['status'], 'passed')
        self.assertTrue(check['required'])
        self.assertIn('$30 300 B WARN', check['detail'])
        self.assertIn('bank headroom WARN', result.stdout)

    def test_bank_headroom_below_floor_fails_build(self):
        self.env['FIXTURE_BANK31_FREE'] = '24'
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        check = self.check('bank_headroom')
        self.assertEqual(check['status'], 'failed')
        self.assertIn('$31 24 B FAIL', check['detail'])
        self.assertNotIn('output_rom', self.receipt['artifacts'])

    def test_flags_restore_after_assembly_failure(self):
        before = (self.root / 'Config/feature_flags.asm').read_bytes()
        self.env['FIXTURE_ASM_EXIT'] = '9'
        self.assertEqual(self.build('--disable', 'fixture').returncode, 9)
        self.assertEqual((self.root / 'Config/feature_flags.asm').read_bytes(), before)
        flags = self.receipt['snapshots']['pre_assembly']['profile']['effective_flags']
        self.assertEqual(flags['ENABLE_FIXTURE'], 0)

    def test_private_palette_consumer_failure_rolls_back_output(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write('Scripts/Generate/gen_wall_profiles.py',
                   'import sys\nif sys.argv[1:2] == ["verify-rom"]:\n'
                   '    print("room $00C uses private kit palette $1A")\n    sys.exit(23)\n')
        self.assertEqual(self.build().returncode, 23, self.result.stderr)
        check = self.check('wall_kit_palette_ownership')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertEqual(self.check('output_rollback')['status'], 'passed')

    def test_generated_native_constants_restore_after_failed_assembly(self):
        path = self.root / '.cache/special_overworld_reader_constants.asm'
        for existed in (True, False):
            with self.subTest(existed=existed):
                if existed:
                    self.write('.cache/special_overworld_reader_constants.asm', 'previous constants')
                elif path.exists():
                    path.unlink()
                self.env['FIXTURE_ASM_EXIT'] = '9'
                self.assertEqual(self.build().returncode, 9)
                self.assertEqual(self.check('native_overworld_constants')['status'], 'passed')
                self.assertEqual(self.check('output_rollback')['status'], 'passed')
                if existed:
                    self.assertEqual(path.read_text(), 'previous constants')
                else:
                    self.assertFalse(path.exists())

    def test_native_resource_cache_rolls_back_after_late_failure(self):
        names = ('.cache/special_overworld_native_source.json',
                 '.cache/special_overworld_native_data.asm',
                 '.cache/binaries/resident-atlas.bin',
                 '.cache/binaries/special-overworld-directory.bin')
        before = {name: self.write(name, 'previous ' + name).read_bytes() for name in names}
        # The legacy preparation removes the stale native-source marker. The
        # fixture assembler changes the remaining managed resource outputs.
        with self.assembler.open('a') as handle:
            for name in names[1:]:
                handle.write(f'\npathlib.Path({name!r}).write_bytes(b"changed resource")\n')
        self.env.update(FIXTURE_ANALYSIS_EXIT='7', OOS_ANALYSIS_FATAL='1')
        self.assertEqual(self.build().returncode, 7, self.result.stderr)
        self.assertEqual({name: (self.root / name).read_bytes() for name in names}, before)
        self.assertEqual(self.check('output_rollback')['status'], 'passed')

    def test_flags_restore_after_success(self):
        before = (self.root / 'Config/feature_flags.asm').read_bytes()
        self.assertEqual(self.build('--disable', 'fixture').returncode, 0, self.result.stderr)
        self.assertEqual((self.root / 'Config/feature_flags.asm').read_bytes(), before)

    def test_unknown_flag_assignment_under_context_is_detected(self):
        self.write('Core/incorrect.asm', '!ENABLE_FIXTURE = 0\n')
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.check('flags')['status'], 'failed')
        self.assertNotIn('output_rom', self.receipt['artifacts'])

    def test_missing_base_produces_failed_receipt(self):
        (self.root / 'Roms/oos999.sfc').unlink()
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.check('base_rom')['status'], 'unavailable')

    def test_base_alias_to_output_is_rejected_before_write(self):
        base = self.root / 'Roms/oos999.sfc'
        before = base.read_bytes()
        (self.root / 'Roms/oos999x.sfc').symlink_to(base)
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(base.read_bytes(), before)

    def test_missing_assembler_preserves_previous_output(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.assembler.unlink()
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(output.read_text(), 'previous candidate')

    def test_no_symbols_cannot_use_stale_shared_analysis(self):
        self.write('Roms/oos999x.sym', 'stale symbols')
        self.env['OOS_REQUIRE_CHECKS'] = 'analysis'
        self.assertNotEqual(self.build('--no-symbols').returncode, 0)
        self.assertEqual(self.check('analysis')['status'], 'unavailable')
        # It was unavailable to this build; failure restores the previous set.
        self.assertEqual((self.root / 'Roms/oos999x.sym').read_text(), 'stale symbols')

    def test_assembler_success_without_symbols_fails(self):
        self.write('Roms/oos999x.sym', 'stale symbols')
        self.env['FIXTURE_OMIT_SYMBOLS'] = '1'
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.receipt['state'], 'failed')

    def test_bad_exact_hooks_fail_before_manifest(self):
        self.assembler = self.assembler.rename(self.assembler.with_name('fake-z3asm'))
        for mode in ('stale', 'empty'):
            with self.subTest(mode=mode):
                self.env['FIXTURE_HOOKS_MODE'] = mode
                self.assertNotEqual(self.build().returncode, 0)
                self.assertEqual(self.check('hooks')['status'], 'failed')
                self.assertNotIn('manifest', self.receipt['artifacts'])

    def test_bank_overlap_failure_fails_build_and_rolls_back(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write('Scripts/Build/check_bank_overlap.py', 'import sys\nsys.exit(5)\n')
        result = self.build()
        self.assertEqual(result.returncode, 5, result.stderr)
        check = self.check('bank_overlap')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertEqual(self.check('output_rollback')['status'], 'passed')

    def test_rom_pack_overlap_failure_fails_build_and_rolls_back(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write('Scripts/Build/check_rom_pack_overlap.py', 'import sys\nsys.exit(6)\n')
        result = self.build()
        self.assertEqual(result.returncode, 6, result.stderr)
        check = self.check('rom_pack_overlap')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertEqual(self.check('output_rollback')['status'], 'passed')

    def test_yaze_owned_writes_failure_fails_build_and_rolls_back(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write('Scripts/Build/check_yaze_owned_writes.py', 'import sys\nsys.exit(7)\n')
        result = self.build()
        self.assertEqual(result.returncode, 7, result.stderr)
        check = self.check('yaze_owned_writes')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertEqual(self.check('output_rollback')['status'], 'passed')

    def test_tile16_pins_failure_fails_build_before_assembly(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write('Scripts/Build/check_tile16_pins.py', 'import sys\nsys.exit(8)\n')
        result = self.build()
        self.assertEqual(result.returncode, 8, result.stderr)
        check = self.check('tile16_pins')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(output.read_text(), 'previous candidate')

    def test_org_overlap_failure_fails_build_and_rolls_back(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write('Scripts/Build/check_org_overlap.py', 'import sys\nsys.exit(9)\n')
        result = self.build()
        self.assertEqual(result.returncode, 9, result.stderr)
        check = self.check('org_overlap')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertEqual(self.check('output_rollback')['status'], 'passed')

    def test_night_sprite_sets_failure_fails_build_before_assembly(self):
        output = self.write('Roms/oos999x.sfc', 'previous candidate')
        self.write(
            'Scripts/Generate/sync_sprite_sets_night_p2_vram.py',
            'import sys\n'
            'assert "--check" in sys.argv and "--rom" in sys.argv and "--root" in sys.argv\n'
            'sys.stderr.write("sprite_sets_night_p2_vram.asm does not match base ROM\\n")\n'
            'sys.exit(1)\n',
        )
        result = self.build()
        self.assertEqual(result.returncode, 1, result.stderr)
        check = self.check('night_sprite_sets')
        self.assertTrue(check['required'])
        self.assertEqual(check['status'], 'failed')
        self.assertEqual(self.receipt['finish']['stage'], 'night_sprite_sets')
        self.assertIn('sprite_sets_night_p2_vram.asm does not match base ROM', result.stderr)
        self.assertEqual(output.read_text(), 'previous candidate')
        self.assertNotIn('output_rom', self.receipt['artifacts'])


if __name__ == '__main__':
    unittest.main()
