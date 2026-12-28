"""The code in ../new with one difference: its migration renames the column in the database."""

from settings import *  # noqa: F403

MIGRATION_MODULES = {"tickets": "immediate_migrations"}
