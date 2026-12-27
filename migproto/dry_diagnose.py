"""What the first SQL error of a dry run depended on (MIGPROTO_DRY_RUN_DIAGNOSE=1).

Facts only, from the plan's own text and the throwaway copy: they never propose a fix, and the
planner decides the repair. Advisory like the rest of the dry run.
"""

import re

from . import db

_MISSING = re.compile(r'relation "(.+?)" does not exist')
_GROUPS = ("SELECT count(*) FROM (SELECT 1 FROM account_user GROUP BY lower(email) "
           "HAVING count(*) > 1) g")


def missing_relation(plan: dict, failed: str, relation: str) -> str:
    """Where the plan's text creates `relation`, relative to the failed stage. Text search, so it
    also sees SQL inside DO blocks, and cannot tell whether a branch runs."""
    name = relation.split(".")[-1].strip('"')
    create = re.compile(
        r'\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:GLOBAL|LOCAL|TEMP|TEMPORARY|UNLOGGED|RECURSIVE|'
        r'MATERIALIZED)\s+)*(?:TABLE|VIEW|SEQUENCE)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:"?\w+"?\.)?"?'
        + re.escape(name) + r'(?![\w$])', re.IGNORECASE)
    ids = [st["id"] for st in plan["stages"]]
    at = ids.index(failed)
    places = [(i, sid) for i, sid in enumerate(ids)
              if any(create.search(sql) for sql in plan["stages"][i].get("sql") or [])]
    if not places:
        return f"{relation} did not exist at this point; no CREATE for it was found in the plan"
    where = ["stage " + sid + (", which runs later" if i > at else ", the stage that failed"
                               if i == at else ", which ran earlier") for i, sid in places]
    return f"{relation} did not exist at this point; the plan has a CREATE for it in " + "; ".join(where)


class Diagnosis:
    def __init__(self, dbname: str, sc, plan: dict):
        self.dbname, self.sc, self.plan = dbname, sc, plan
        self.groups = [("before the first stage", self._count())] if sc.merges else []

    def _count(self) -> int:
        return db.query(self.dbname, _GROUPS)[0][0]

    def after(self, sid: str) -> None:
        if self.sc.merges:
            self.groups.append((f"after {sid}", self._count()))

    def explain(self, sid: str, exc: Exception) -> list[str]:
        if isinstance(exc, db.psycopg.errors.UndefinedTable):
            m = _MISSING.search(exc.diag.message_primary or "")
            return [missing_relation(self.plan, sid, m.group(1))] if m else []
        if (self.sc.merges and isinstance(exc, db.psycopg.errors.UniqueViolation)
                and exc.diag.table_name == "account_user"):
            counts = "; ".join(f"{n} {when}" for when, n in
                               [*self.groups, (f"when {sid} failed", self._count())])
            return ["groups of customers whose emails differ only in capitals: " + counts]
        return []
