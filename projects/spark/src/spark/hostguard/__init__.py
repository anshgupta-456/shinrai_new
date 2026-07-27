"""The only module permitted to inspect the host OS.

Everything the runtime knows about swap, hibernation, core dumps and mounts is read
here, behind one Protocol, so that the zero-persistence claim has a single auditable
implementation and every other module can be tested without a Linux host.

Why these four controls and not a longer list: they are the mechanisms by which the
contents of GPU or host memory reach a disk *without any code writing a file*. A swap
file, a hibernation image and a core dump are all kernel-initiated copies of memory,
and a writable disk mount is the one that looks harmless in review. A server whose
entire premise is that it forgets cannot leave those four open and mean it.

The module asserts. It never remediates: a process that quietly disables swap on a host
it does not own has exceeded its authority, and the operator would never learn that
their deployment was wrong.
"""
