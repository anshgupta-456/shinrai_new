import re

with open('tests/gpu/test_hot_swap.py', 'r') as f:
    c = f.read()

# move imports
c = c.replace('from tests.fixtures.signing import Signer\n', '')
c = c.replace('import pytest', 'import pytest\nfrom dataclasses import replace\nfrom tests.fixtures.signing import Signer\nfrom spark.interfaces.runner import ExecuteKind, ExecuteRequest\n')
# remove inline imports
c = c.replace('        from spark.interfaces.runner import ExecuteKind, ExecuteRequest\n', '')
c = c.replace('            from dataclasses import replace\n', '')
# fix line length
c = c.replace('registry = PluginRegistry(FilesystemPluginSource(tmp_path), signer.verifier(), metrics, require_signatures=False)', 'registry = PluginRegistry(\n        FilesystemPluginSource(tmp_path), signer.verifier(), metrics, require_signatures=False\n    )')
# fix TypeError and unused
c = c.replace('raise RuntimeError(f\"Manifest not found: {requested}\")', 'raise TypeError(f\"Manifest not found: {requested}\")')
c = c.replace('manifest: Any = manifest_res.value\n', '')
# fix create_task
c = c.replace('_ = asyncio.create_task(manager.drain', 'drain_task = asyncio.create_task(manager.drain')

with open('tests/gpu/test_hot_swap.py', 'w') as f:
    f.write(c)

with open('tests/unit/test_models_manager.py', 'r') as f:
    c = f.read()

c = c.replace('    import asyncio\n', '')
c = c.replace('import pytest', 'import pytest\nimport asyncio\nfrom unittest.mock import patch\nimport contextlib\n')
c = c.replace('_boom(*args: Any, **kwargs: Any)', '_boom(*_: Any, **__: Any)')
c = c.replace('    from unittest.mock import patch\n', '')
c = c.replace('    with patch.object(harness.residency, "record", new=_boom), contextlib.suppress(Exception):\n', '    with patch.object(harness.residency, "record", new=_boom), contextlib.suppress(Exception):\n')
c = c.replace('_ = asyncio.create_task(manager.drain', 'drain_task = asyncio.create_task(manager.drain')

with open('tests/unit/test_models_manager.py', 'w') as f:
    f.write(c)
