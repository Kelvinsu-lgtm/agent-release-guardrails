"""releasekit: two-phase, hash-pinned release tooling.

Phase 1 (plan) is read-only and produces a plan that a reviewer can pin.
Phase 2 (apply) refuses to run unless everything still matches the pins,
switches releases atomically, verifies the result, and never rolls back on
its own: after the switch, any failure stops and reports.
"""

__version__ = "0.1.0"
