"""Dry run, optional part (MIGPROTO_DRY_RUN_RACE=1): customers change while the copy stage runs.

One session of the dry run cannot see what goes wrong when a customer is edited or deleted at the
moment the copy reaches them, or when the connection drops halfway. This makes both happen once,
on the throwaway copy, and reports what was lost. The planners already know these rules. The
strict checks force their own changes on other customers, and the runner alone decides.
"""

from ..databases.postgresql import db
from ..definitions import merge_data, merge_state
from ..runner import strict

EDITED = "edited while the plan ran"
HOLD_S = 5.0   # for a copy that skips locked rows; the copy itself takes well under a second here


class Race:
    """The changes for one dry run, and what became of them."""

    MSG = "one customer was edited and one deleted while this stage ran"

    def __init__(self, dbname: str, sc, stage: str | None):
        self.dbname, self.sc, self.stage = dbname, sc, stage
        self.refused: dict[int, str] = {}
        self.interrupted = self.done = False
        # Customers without addresses, so that nothing else keeps them from being deleted.
        pks = [r[0] for r in db.query(dbname, "SELECT id FROM account_user u WHERE NOT is_staff "
                                      "AND NOT EXISTS (SELECT 1 FROM account_user_addresses a "
                                      "WHERE a.user_id = u.id) ORDER BY id")]
        self.edited, self.deleted = pks[len(pks) // 3], pks[len(pks) // 2]

    def wants(self, stage: dict) -> bool:
        return stage["id"] == self.stage and not self.done

    def edits(self) -> list[tuple[str, int]]:
        return [(f"UPDATE account_user SET note = '{EDITED}' WHERE id = %s", self.edited),
                ("DELETE FROM account_user WHERE id = %s", self.deleted)]

    def run(self, execute):
        """`execute` runs the stage's SQL. It runs again from the start if we cut it off."""
        with strict.edits_during(self.dbname, self.edits(), cut=True, hold_s=HOLD_S) as race:
            try:
                out = execute()
            except Exception as exc:
                if not (race.cut_off and db.lost(exc)):
                    raise
                race.rerun = self.interrupted = True
                try:
                    out = execute()
                except Exception as again:
                    raise RuntimeError("the connection dropped halfway, and running the stage "
                                       f"again from its first statement failed: {again}") from again
        self.refused, self.done = race.refused, True
        return out

    def problems(self) -> list[str]:
        """What was lost, wherever the new version would look for it."""
        if not self.done:
            return []
        out = [f"stage {self.stage}: a customer could not be {what} while it ran ({why})"
               for pk, what in ((self.edited, "edited"), (self.deleted, "deleted"))
               for why in [self.refused.get(pk)] if why]
        table, key, col = ((self.sc.moved_to, "user_id", "note") if self.sc.moved_to else
                           ("account_user", "id", self.sc.change["new_column"]))
        if col not in db.columns(self.dbname, table):
            return out   # not there yet, or reported elsewhere
        found = dict(db.query(self.dbname, f"SELECT {key}, {col} FROM {table} WHERE {key} = ANY(%s)",
                              ([self.edited, self.deleted],)))
        if self.edited not in self.refused and found.get(self.edited) != EDITED:
            out.append(f"stage {self.stage}: a customer's note was changed while it ran, and "
                       f"{table}.{col} does not have the change")
        if self.deleted not in self.refused and self.deleted in found:
            out.append(f"stage {self.stage}: a customer was deleted while it ran, and is still in "
                       f"{table}")
        return out


class MergeRace:
    """The same for the merge-duplicates case: while a stage reaches one group, an order of the
    customer who will be removed is being saved, and another duplicate is edited."""

    MSG = ("while this stage ran, an order was being saved for a customer who is merged away, and "
           "another duplicate was edited")

    def __init__(self, dbname: str):
        self.dbname, self.stage = dbname, None
        self.interrupted, self._found = False, []
        customers = merge_state.snapshot(dbname).customers
        groups = [g for g in merge_state.groups(customers) if len(g) == 2]
        self.ordering, self.edited = groups[0][1], groups[1][1]
        self.keeper = groups[0][0]
        self.placed = 0
        self.orders = self._owned()

    def _owned(self) -> int:
        return db.query(self.dbname, "SELECT count(*) FROM order_order WHERE user_id = %s",
                        (self.ordering,))[0][0]

    def wants(self, stage: dict) -> bool:
        """Until the merge has reached the customer whose order is being saved."""
        if self._owned() < self.orders:
            return False
        self.stage, self.cut = stage["id"], stage["phase"] != "expand"
        return True

    def run(self, execute):
        from ..runner.strict_merge import RENAME, count_order
        with strict.edits_during(self.dbname, [(merge_data.NEW_ORDER, self.ordering),
                                               (RENAME, self.edited)], self.cut, HOLD_S) as race:
            try:
                out = execute()
            except Exception as exc:
                if not (race.cut_off and db.lost(exc)):
                    raise
                race.rerun = self.interrupted = True
                try:
                    out = execute()
                except Exception as again:
                    raise RuntimeError("the connection dropped halfway, and running the stage "
                                       f"again from its first statement failed: {again}") from again
        why = race.refused.get(self.ordering)
        if why:
            self._found.append(f"stage {self.stage}: an order for a customer who is merged away "
                               f"was being saved while it ran, and could not be saved ({why})")
        else:
            self.placed += 1
            self.orders += 1
            why = count_order(self.dbname, self.ordering)
            if why:
                self._found.append(f"stage {self.stage}: while it ran, {why}")
        if self.edited in race.refused:
            self._found.append(f"stage {self.stage}: a duplicate could not be edited while it ran "
                               f"({race.refused[self.edited]})")
        return out

    def problems(self) -> list[str]:
        found, self._found = self._found, []
        return found


def for_plan(dbname: str, sc, plan: dict) -> Race | MergeRace | None:
    """None when the case has no forced changes, or the plan copies nothing before the old
    version stops."""
    if sc.merges:
        return MergeRace(dbname)
    stage = strict.copy_stage(plan) if sc.rename_hooks or sc.moved_to else None
    return Race(dbname, sc, stage) if stage else None
