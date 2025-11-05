import sys, types

# minimal stubs
openpilot = types.ModuleType('openpilot')
selfdrive = types.ModuleType('openpilot.selfdrive')
test_mod = types.ModuleType('openpilot.selfdrive.test')
process_pkg = types.ModuleType('openpilot.selfdrive.test.process_replay')

selfdrive.test = test_mod
test_mod.process_replay = process_pkg
openpilot.selfdrive = selfdrive

process_pkg.process_replay = types.SimpleNamespace(
    get_process_config=lambda name: types.SimpleNamespace(proc_name=name),
    run_process_replay=lambda route, segment, process_configs: 0,
)

sys.modules['openpilot'] = openpilot
sys.modules['openpilot.selfdrive'] = selfdrive
sys.modules['openpilot.selfdrive.test'] = test_mod
sys.modules['openpilot.selfdrive.test.process_replay'] = process_pkg

import tools.replay.run_perception_replay as tool
print(tool.run('demo', None))
