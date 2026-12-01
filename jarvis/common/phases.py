"""What an extracted phase method returns when it runs to its end (reports/ARCHITECTURE_PLAN_2026-12-01.md).

A long method split into `_cycle_*` / `_pos_*` phase methods keeps its early `return`s verbatim. A phase
that can return early hands back `PhaseDone(outputs)` when it finishes normally; any other value is the
original method's early return, which the caller passes on unchanged.
"""


class PhaseDone(tuple):
    """The phase ran to its end; the tuple holds its outputs in order."""
