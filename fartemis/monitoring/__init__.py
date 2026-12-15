"""Operational monitoring: reusable alerting, stateless.

``messaging`` is the raw transport (never raises on config errors; raises
on transport failure). ``services.send_alert`` is the operational layer: it
fan-outs across channels, never raises and degrades gracefully. Exceptions
are owned by Sentry; Slack is for operational alerts, not exception capture.
"""
