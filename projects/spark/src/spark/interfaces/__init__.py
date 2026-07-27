"""Protocol definitions, and nothing else.

This is the seam that makes the runtime testable and the plugin system real: every
other module depends on these Protocols rather than on one another's concrete types.
It imports ``common`` only, enforced in CI rather than by convention.

Must contain no logic, no defaults, and no import of a concrete module.
"""
