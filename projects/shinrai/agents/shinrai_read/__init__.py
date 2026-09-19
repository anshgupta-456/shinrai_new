"""shinrai_read — SHINRAI's READ-class agent tools (P9·4).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A DELIBERATE sibling of ``shinrai`` (the mint-only package): that package is
AST-walled against every I/O import (the moat's mutant-D gate) and must stay
that way, so tools that READ tenant data live here instead. The inverse wall
applies to THIS package: it may speak loopback HTTP to the Core BE's
service-key-gated /internal/read channel, and it must NEVER import the moat
signer or mint core — reading and writing are different trust classes and
never share a module. Enforced by shinrai_read/tests/test_read_walls.py
(and BE moat-loop.smoke Mutant D').
"""
