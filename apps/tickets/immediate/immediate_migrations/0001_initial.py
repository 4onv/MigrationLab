from importlib import import_module

Migration = import_module("tickets.migrations.0001_initial").Migration
