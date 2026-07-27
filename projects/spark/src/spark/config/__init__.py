"""Turns an untyped environment into one typed, validated ``Settings`` tree.

Keeps ``os.environ`` out of every other module, so a configuration error surfaces at
startup instead of on the first request. Only ``bootstrap`` and ``__main__`` may
import this package; every other module receives its slice as a constructor
argument.
"""
