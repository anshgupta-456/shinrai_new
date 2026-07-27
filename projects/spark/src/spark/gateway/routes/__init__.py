"""HTTP endpoints. Thin by contract: parse, delegate, serialise.

A route that makes a decision is a defect — decisions belong to the scheduler and
the model manager, where they can be recorded and tested.
"""
