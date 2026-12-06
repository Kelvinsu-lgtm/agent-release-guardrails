"""paritykit: per-role UI parity capture and diff.

Logs in as one test account per role, loads every page in every language and
viewport, records what a user could actually see and call, and diffs two runs
(baseline vs candidate) while separating real differences from timing noise.
"""

__version__ = "0.1.0"
