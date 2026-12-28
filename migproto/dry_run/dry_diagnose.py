"""Advisory context for the first SQL error on a disposable dry-run copy."""

import re

from pglast import scan
from pglast.parser import ParseError

from ..databases.postgresql import db

_MISSING = re.compile(r'^relation "([^"]+)" does not exist$')
_GROUPS = ("SELECT count(*) FROM (SELECT 1 FROM public.account_user WHERE email IS NOT NULL "
           "GROUP BY pg_catalog.lower(email) HAVING count(*) > 1) g")
_EMAIL_KEY = re.compile(r'^Key \((?:email|lower\(email(?:::text)?\)|lower\(\(email\)::text\))\)=')
_IDENTIFIER = r'(?:"(?:[^"]|"")+"|[a-zA-Z_][\w$]*)'
_CREATE = re.compile(
    r'CREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:GLOBAL|LOCAL|TEMP|TEMPORARY|UNLOGGED|RECURSIVE|'
    r'MATERIALIZED)\s+)*(?:TABLE|VIEW|SEQUENCE)\s+(?:IF\s+NOT\s+EXISTS\s+)?'
    rf'(?:(?P<schema>{_IDENTIFIER})\s+\.\s+)?(?P<name>{_IDENTIFIER})(?=\s|$)',
    re.IGNORECASE,
)
_DOLLAR = re.compile(r'^\$(?:[a-zA-Z_]\w*)?\$')


def _tokens(sql: str) -> list[tuple[str, str]]:
    try:
        return [(t.name, sql[t.start:t.end + 1]) for t in scan(sql)
                if t.name not in {"SQL_COMMENT", "C_COMMENT"}]
    except ParseError:
        return []


def _names(sql: str):
    tokens = _tokens(sql)
    # Start only at a CREATE keyword, outside comments and quoted data.
    for i, (kind, _) in enumerate(tokens):
        if kind == "CREATE":
            text = " ".join(value for _, value in tokens[i:i + 15])
            match = _CREATE.match(text)
            if match:
                yield match
    if len(tokens) < 2 or tokens[0][0] != "DO" or tokens[1][0] != "SCONST":
        return
    body = tokens[1][1]
    delimiter = _DOLLAR.match(body)
    if delimiter:
        for kind, value in _tokens(body[delimiter.end():-delimiter.end()]):
            if kind == "SCONST" and value.startswith("'"):
                # A DDL-looking literal in procedural code is only a mention.
                literal = value[1:-1].lstrip()
                # Lex the literal as SQL without considering any later strings.
                text = " ".join(token for _, token in _tokens(literal)[:15])
                match = _CREATE.match(text)
                if match:
                    yield match


def _identifier(value: str) -> str:
    return value[1:-1].replace('""', '"') if value.startswith('"') else value.lower()


def missing_relation(plan: dict, failed: str, relation: str) -> str:
    # PostgreSQL's missing-relation message uses catalog spelling inside its quotes.
    target = tuple(relation.split("."))
    ids = [stage["id"] for stage in plan["stages"]]
    at = ids.index(failed)
    where = []
    for i, stage in enumerate(plan["stages"]):
        for sql in stage.get("sql") or []:
            matches = (tuple(_identifier(part) for part in match.groups() if part)
                       for match in _names(sql))
            if target in matches:
                when = ("listed later" if i > at else "the failed stage" if i == at
                        else "listed earlier")
                where.append(f"stage {stage['id']} ({when})")
                break
    prefix = f"PostgreSQL reported missing relation {relation}."
    if not where:
        return f"{prefix} No matching CREATE text found."
    return (f"{prefix} Matching CREATE text appears in {', '.join(where)}. "
            "Execution or dependency is unverified.")


class Diagnosis:
    def __init__(self, dbname: str, sc, plan: dict):
        self.dbname, self.sc, self.plan = dbname, sc, plan
        self.groups = [("before the first stage", self._count())] if sc.merges else []

    def _count(self) -> int | None:
        try:
            db.guard_target(db.PG_HOST, self.dbname)
            with db.psycopg.connect(db.url(self.dbname), autocommit=True, connect_timeout=2,
                                    options="-c statement_timeout=1000 -c default_transaction_read_only=on") as conn:
                return conn.execute(_GROUPS).fetchone()[0]
        except db.psycopg.Error:
            return None

    def after(self, sid: str) -> None:
        if self.sc.merges:
            self.groups.append((f"after {sid}", self._count()))

    def explain(self, sid: str, exc: Exception) -> list[str]:
        if isinstance(exc, db.psycopg.errors.UndefinedTable):
            m = _MISSING.match(exc.diag.message_primary or "")
            return [missing_relation(self.plan, sid, m.group(1))] if m else []
        if (self.sc.merges and isinstance(exc, db.psycopg.errors.UniqueViolation)
                and exc.diag.schema_name == "public" and exc.diag.table_name == "account_user"
                and _EMAIL_KEY.match(exc.diag.message_detail or "")):
            groups = [*self.groups, (f"when {sid} failed", self._count())]
            counts = ", ".join(f"{n if n is not None else 'unavailable'} {when}"
                               for when, n in groups)
            return ["Groups sharing lower(email): " + counts]
        return []
