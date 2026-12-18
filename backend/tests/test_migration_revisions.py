"""Идентификаторы ревизий Alembic: длина не больше varchar(32) в alembic_version."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_VERSION_LENGTH = 32


def test_revision_ids_fit_alembic_version() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    script = ScriptDirectory.from_config(config)

    revisions = [revision.revision for revision in script.walk_revisions()]
    assert revisions, "в alembic не найдено ни одной ревизии"

    too_long = {
        revision: len(revision) for revision in revisions if len(revision) > ALEMBIC_VERSION_LENGTH
    }
    assert not too_long, (
        f"идентификаторы ревизий длиннее {ALEMBIC_VERSION_LENGTH} символов: {too_long}"
    )
