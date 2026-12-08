"""Pathway Change Programs (PCP): how a free LLM recommendation is expressed as concrete edits of case paths.

A PCP is NOT a choice from a list of predefined fixes. It is a small program of basic trace edits (remove, insert,
re-time, cut a loop, parallelise, reorder, reroute, change a branch share) plus a case selector, written for one
specific recommendation. The edits describe what changes in the event log, not which solution is used.

Modules: `profile` (what the log contains), `validator` (deterministic checks + outcome class), `macros` (the former
O1/O2/O4/O5/none written as PCPs; used only by tests and by the old-design comparison arm of the evaluation).
"""
