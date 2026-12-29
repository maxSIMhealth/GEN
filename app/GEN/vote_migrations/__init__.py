"""
Migrations for the third-party "vote" app (django-vote), vendored from
django-vote 2.5.0 (Apache License 2.0) and selected via MIGRATION_MODULES.

Why: django-vote 2.5.0 ships 0001_squashed_0005_alter_vote_id, which claims to
replace a migration ("0005_alter_vote_id") that no release ever shipped. On
databases created with django-vote <= 2.4 this makes the migration history
inconsistent (`makemigrations` fails), and the squash also switches Vote.id to
BigAutoField, which does not match GEN's DEFAULT_AUTO_FIELD (AutoField).

These are django-vote's own migrations 0001-0004 (as shipped since 2017) plus
its new 0005 (index rename for Django 5.1+), without the broken squash. Check
this folder when upgrading django-vote: copy any new upstream migration here.
"""
