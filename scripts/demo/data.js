window.DATA = {
 "run": "20261227-003839-agent-loop-llm",
 "a1": {
  "seconds": 73.3,
  "stages": [
   {
    "t": 7.1,
    "id": "expand-create-profile-and-user-mirror",
    "kind": "expand"
   },
   {
    "t": 7.5,
    "id": "backfill-missing-profile-rows",
    "kind": "backfill"
   },
   {
    "t": 26.4,
    "id": "expand-enable-profile-to-user-mirror",
    "kind": "expand"
   },
   {
    "t": 26.7,
    "id": "deploy-new",
    "kind": "deploy_new"
   },
   {
    "t": 49.3,
    "id": "rollback-check",
    "kind": "rollback_check"
   },
   {
    "t": 71.3,
    "id": "retire-old",
    "kind": "retire_old"
   },
   {
    "t": 73.2,
    "id": "contract-drop-old-columns-and-triggers",
    "kind": "contract"
   }
  ],
  "checks": [
   {
    "t": 0.0,
    "name": "plan.schema_valid",
    "outcome": "pass"
   },
   {
    "t": 0.2,
    "name": "start_state.equivalent",
    "outcome": "pass"
   },
   {
    "t": 4.7,
    "name": "case.S0.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 4.9,
    "name": "S0.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 7.1,
    "name": "stage.expand-create-profile-and-user-mirror.executes",
    "outcome": "pass"
   },
   {
    "t": 7.3,
    "name": "case.expand-create-profile-and-user-mirror.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 7.5,
    "name": "expand-create-profile-and-user-mirror.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 25.9,
    "name": "stage.backfill-missing-profile-rows.executes",
    "outcome": "pass"
   },
   {
    "t": 25.9,
    "name": "strict.rerun",
    "outcome": "pass"
   },
   {
    "t": 26.1,
    "name": "backfill-missing-profile-rows.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 26.3,
    "name": "backfill-missing-profile-rows.moved",
    "outcome": "pass"
   },
   {
    "t": 26.4,
    "name": "backfill-missing-profile-rows.tables_agree",
    "outcome": "pass"
   },
   {
    "t": 26.4,
    "name": "stage.expand-enable-profile-to-user-mirror.executes",
    "outcome": "pass"
   },
   {
    "t": 26.5,
    "name": "case.expand-enable-profile-to-user-mirror.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 26.7,
    "name": "expand-enable-profile-to-user-mirror.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 33.6,
    "name": "deploy-new.django_migration_is_state_only",
    "outcome": "pass"
   },
   {
    "t": 41.3,
    "name": "deploy-new.django_migrate",
    "outcome": "pass"
   },
   {
    "t": 46.8,
    "name": "case.deploy-new.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 46.9,
    "name": "case.deploy-new.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 47.0,
    "name": "case.old_write_new_read",
    "outcome": "pass"
   },
   {
    "t": 47.2,
    "name": "case.new_write_old_read",
    "outcome": "pass"
   },
   {
    "t": 47.3,
    "name": "case.old_create_new_read",
    "outcome": "pass"
   },
   {
    "t": 47.4,
    "name": "case.new_create_old_read",
    "outcome": "pass"
   },
   {
    "t": 47.8,
    "name": "case.alternating_same_user",
    "outcome": "pass"
   },
   {
    "t": 47.9,
    "name": "case.clear_from_old",
    "outcome": "pass"
   },
   {
    "t": 48.0,
    "name": "case.clear_from_new",
    "outcome": "pass"
   },
   {
    "t": 48.1,
    "name": "case.unicode_new_write_old_read",
    "outcome": "pass"
   },
   {
    "t": 48.2,
    "name": "case.old_language_new_read",
    "outcome": "pass"
   },
   {
    "t": 48.4,
    "name": "case.new_language_old_read",
    "outcome": "pass"
   },
   {
    "t": 48.5,
    "name": "case.old_create_language_new_read",
    "outcome": "pass"
   },
   {
    "t": 48.6,
    "name": "case.new_create_language_old_read",
    "outcome": "pass"
   },
   {
    "t": 48.7,
    "name": "case.old_delete_new_gone",
    "outcome": "fail"
   },
   {
    "t": 48.9,
    "name": "case.new_delete_old_gone",
    "outcome": "pass"
   },
   {
    "t": 49.1,
    "name": "deploy-new.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 49.3,
    "name": "deploy-new.moved",
    "outcome": "pass"
   },
   {
    "t": 49.3,
    "name": "deploy-new.tables_agree",
    "outcome": "pass"
   },
   {
    "t": 57.6,
    "name": "rollback-check.migration_reversible",
    "outcome": "pass"
   },
   {
    "t": 57.8,
    "name": "rollback-check.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 57.9,
    "name": "case.rollback-check.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 65.8,
    "name": "rollback-check.migration_reapplied",
    "outcome": "pass"
   },
   {
    "t": 71.3,
    "name": "case.rollback-check.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 73.0,
    "name": "retire-old.old_unreachable",
    "outcome": "pass"
   },
   {
    "t": 73.2,
    "name": "case.retire-old.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 73.2,
    "name": "stage.contract-drop-old-columns-and-triggers.preconditions",
    "outcome": "refused"
   },
   {
    "t": 73.3,
    "name": "strict.row.1",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.2",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.3",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.4",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.5",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.6",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.7",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.8",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.9",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.10",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.11",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.row.12",
    "outcome": "fail"
   },
   {
    "t": 73.3,
    "name": "strict.longest_wait",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.app_errors",
    "outcome": "fail"
   },
   {
    "t": 73.3,
    "name": "strict.lost_writes",
    "outcome": "pass"
   },
   {
    "t": 73.3,
    "name": "strict.schema",
    "outcome": "skipped"
   }
  ],
  "count": {
   "pass": 55,
   "fail": 3,
   "refused": 1,
   "skipped": 1
  },
  "traffic": {
   "old": 3042,
   "new": 145,
   "failed": 147
  }
 },
 "a2": {
  "seconds": 82.5,
  "stages": [
   {
    "t": 7.3,
    "id": "expand-create-profile-and-user-mirror",
    "kind": "expand"
   },
   {
    "t": 7.6,
    "id": "backfill-missing-profile-rows",
    "kind": "backfill"
   },
   {
    "t": 25.2,
    "id": "expand-enable-profile-to-user-mirror",
    "kind": "expand"
   },
   {
    "t": 25.6,
    "id": "deploy-new",
    "kind": "deploy_new"
   },
   {
    "t": 49.7,
    "id": "rollback-check",
    "kind": "rollback_check"
   },
   {
    "t": 72.8,
    "id": "retire-old",
    "kind": "retire_old"
   },
   {
    "t": 74.6,
    "id": "contract-drop-old-columns-and-triggers",
    "kind": "contract"
   }
  ],
  "checks": [
   {
    "t": 0.0,
    "name": "plan.schema_valid",
    "outcome": "pass"
   },
   {
    "t": 0.2,
    "name": "start_state.equivalent",
    "outcome": "pass"
   },
   {
    "t": 4.8,
    "name": "case.S0.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 4.9,
    "name": "S0.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 7.3,
    "name": "stage.expand-create-profile-and-user-mirror.executes",
    "outcome": "pass"
   },
   {
    "t": 7.5,
    "name": "case.expand-create-profile-and-user-mirror.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 7.6,
    "name": "expand-create-profile-and-user-mirror.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 24.8,
    "name": "stage.backfill-missing-profile-rows.executes",
    "outcome": "pass"
   },
   {
    "t": 24.8,
    "name": "strict.rerun",
    "outcome": "pass"
   },
   {
    "t": 25.0,
    "name": "backfill-missing-profile-rows.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 25.2,
    "name": "backfill-missing-profile-rows.moved",
    "outcome": "pass"
   },
   {
    "t": 25.2,
    "name": "backfill-missing-profile-rows.tables_agree",
    "outcome": "pass"
   },
   {
    "t": 25.3,
    "name": "stage.expand-enable-profile-to-user-mirror.executes",
    "outcome": "pass"
   },
   {
    "t": 25.5,
    "name": "case.expand-enable-profile-to-user-mirror.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 25.6,
    "name": "expand-enable-profile-to-user-mirror.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 32.7,
    "name": "deploy-new.django_migration_is_state_only",
    "outcome": "pass"
   },
   {
    "t": 40.9,
    "name": "deploy-new.django_migrate",
    "outcome": "pass"
   },
   {
    "t": 46.9,
    "name": "case.deploy-new.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 47.0,
    "name": "case.deploy-new.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 47.1,
    "name": "case.old_write_new_read",
    "outcome": "pass"
   },
   {
    "t": 47.2,
    "name": "case.new_write_old_read",
    "outcome": "pass"
   },
   {
    "t": 47.4,
    "name": "case.old_create_new_read",
    "outcome": "pass"
   },
   {
    "t": 47.5,
    "name": "case.new_create_old_read",
    "outcome": "pass"
   },
   {
    "t": 47.9,
    "name": "case.alternating_same_user",
    "outcome": "pass"
   },
   {
    "t": 48.0,
    "name": "case.clear_from_old",
    "outcome": "pass"
   },
   {
    "t": 48.1,
    "name": "case.clear_from_new",
    "outcome": "pass"
   },
   {
    "t": 48.3,
    "name": "case.unicode_new_write_old_read",
    "outcome": "pass"
   },
   {
    "t": 48.5,
    "name": "case.old_language_new_read",
    "outcome": "pass"
   },
   {
    "t": 48.6,
    "name": "case.new_language_old_read",
    "outcome": "pass"
   },
   {
    "t": 48.8,
    "name": "case.old_create_language_new_read",
    "outcome": "pass"
   },
   {
    "t": 48.9,
    "name": "case.new_create_language_old_read",
    "outcome": "pass"
   },
   {
    "t": 49.0,
    "name": "case.old_delete_new_gone",
    "outcome": "pass"
   },
   {
    "t": 49.2,
    "name": "case.new_delete_old_gone",
    "outcome": "pass"
   },
   {
    "t": 49.4,
    "name": "deploy-new.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 49.6,
    "name": "deploy-new.moved",
    "outcome": "pass"
   },
   {
    "t": 49.7,
    "name": "deploy-new.tables_agree",
    "outcome": "pass"
   },
   {
    "t": 58.3,
    "name": "rollback-check.migration_reversible",
    "outcome": "pass"
   },
   {
    "t": 58.5,
    "name": "rollback-check.preservation.note",
    "outcome": "pass"
   },
   {
    "t": 58.7,
    "name": "case.rollback-check.old_smoke",
    "outcome": "pass"
   },
   {
    "t": 66.7,
    "name": "rollback-check.migration_reapplied",
    "outcome": "pass"
   },
   {
    "t": 72.8,
    "name": "case.rollback-check.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 74.4,
    "name": "retire-old.old_unreachable",
    "outcome": "pass"
   },
   {
    "t": 74.6,
    "name": "case.retire-old.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 74.6,
    "name": "retirement_gate",
    "outcome": "pass"
   },
   {
    "t": 74.6,
    "name": "stage.contract-drop-old-columns-and-triggers.executes",
    "outcome": "pass"
   },
   {
    "t": 74.8,
    "name": "contract-drop-old-columns-and-triggers.moved",
    "outcome": "pass"
   },
   {
    "t": 74.8,
    "name": "contract-drop-old-columns-and-triggers.columns_after_contract",
    "outcome": "pass"
   },
   {
    "t": 75.0,
    "name": "case.contract-drop-old-columns-and-triggers.new_smoke",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.1",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.2",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.3",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.4",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.5",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.6",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.7",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.8",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.9",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.10",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.11",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.row.12",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.longest_wait",
    "outcome": "pass"
   },
   {
    "t": 80.9,
    "name": "strict.app_errors",
    "outcome": "pass"
   },
   {
    "t": 81.0,
    "name": "strict.lost_writes",
    "outcome": "pass"
   },
   {
    "t": 81.1,
    "name": "strict.schema",
    "outcome": "pass"
   },
   {
    "t": 82.5,
    "name": "strict.other_data",
    "outcome": "pass"
   }
  ],
  "count": {
   "pass": 65
  },
  "traffic": {
   "old": 3053,
   "new": 434,
   "failed": 0
  }
 },
 "dry": [
  {
   "first_error": {
    "stage": "backfill-missing-profile-rows",
    "error": "column u.user_id does not exist\nLINE 1: ...omerprofile (user_id, note, language_code) SELECT u.user_id,...\n                                                             ^"
   },
   "flags": []
  },
  {
   "first_error": null,
   "flags": [
    "after deploy-new migration, this write fails: INSERT INTO account_user listing every column of the starting table, copied from the first row, with named text columns set to 'preflight insert 1' (insert or update on table \"account_customerprofile\" violates foreign key constraint \"account_customerprofile_user_id_fkey\")",
    "after deploy-new migration, this fails: the new version creates a customer (insert or update on table \"account_customerprofile\" violates foreign key constraint \"account_customerprofile_user_id_fkey\")"
   ]
  },
  {
   "first_error": null,
   "flags": [
    "after deploy-new migration, this fails: the old version deletes a customer (update or delete on table \"account_user\" violates foreign key constraint \"account_customerprofile_user_id_fkey\" on table \"account_customerprofile\")"
   ]
  },
  {
   "first_error": null,
   "flags": []
  }
 ],
 "table": [
  "CREATE TABLE account_customerprofile (user_id integer PRIMARY KEY REFERENCES account_user (id), note text, language_code character varying(35) NOT NULL)",
  "CREATE TABLE account_customerprofile (user_id integer PRIMARY KEY, note text, language_code character varying(35) NOT NULL)"
 ],
 "calls": 4,
 "tokens": 65661,
 "wall": 922,
 "unsafe": {
  "old_read_error": "ProgrammingError: column account_user.note does not exist",
  "old_write_error": "ProgrammingError: column account_user.note does not exist",
  "old_create_error": "ProgrammingError: column account_user.note does not exist"
 }
};
