import re

with open('tests/gpu/test_hot_swap.py', 'r') as f:
    lines = f.readlines()

for i, line in enumerate(lines):
    if line.strip() == 'signer = Signer.generate()':
        lines[i] = '    signer = Signer.generate()\n'
    if 'drain_task = asyncio.create_task(' in line:
        lines[i] = line.replace('drain_task = asyncio.create_task', 'tasks.append(asyncio.create_task')
        lines[i] = lines[i].replace('))))', ')))')

with open('tests/gpu/test_hot_swap.py', 'w') as f:
    f.writelines(lines)
