"""The request pipeline: correlation, identity, limits, and error mapping.

Identity failures deny the request. There is no anonymous tenant to fall back to.
"""
