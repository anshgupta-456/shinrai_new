"""Logging, metrics, decision records, and correlation.

Cross-cutting, so it belongs to no single subsystem. It also owns redaction, which
is a privacy control and therefore needs exactly one place to be audited. The
structlog and Prometheus dependencies are confined to this package so the backends
stay swappable.
"""
