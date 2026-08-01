import re

with open('tests/gpu/test_hot_swap.py', 'r') as f:
    c = f.read()

c = c.replace(
    'tasks.append(asyncio.create_task(manager.drain(digest1, Deadline.after(clock, Millis(120_000)))))',
    'tasks.append(\n            asyncio.create_task(manager.drain(digest1, Deadline.after(clock, Millis(120_000))))\n        )'
)
c = c.replace(
    'tasks.append(asyncio.create_task(manager.drain(digest2, Deadline.after(clock, Millis(120_000)))))',
    'tasks.append(\n                asyncio.create_task(manager.drain(digest2, Deadline.after(clock, Millis(120_000))))\n            )'
)

with open('tests/gpu/test_hot_swap.py', 'w') as f:
    f.write(c)

with open('tests/unit/test_models_manager.py', 'r') as f:
    c = f.read()

c = c.replace('_ = asyncio.create_task(', 'drain_task = asyncio.create_task(')

with open('tests/unit/test_models_manager.py', 'w') as f:
    f.write(c)
