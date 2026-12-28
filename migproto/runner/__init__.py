"""Executes a plan against both application versions and decides the verdict.

Holds the stages, the mandatory checks, the strict checks and their traffic. May import `core`, `databases`,
`definitions` and `apps`. Callers outside use `migproto.runner_api`, never this package's `staged.run`.
"""
