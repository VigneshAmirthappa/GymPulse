from sqlalchemy import create_engine, inspect

from app.helpers.models import Base

EXPECTED_TABLES = {
    "users",
    "branches",
    "plans",
    "pt_packages",
    "members",
    "uploads",
    "payments",
    "revenue_targets",
    "campaigns",
    "campaign_drafts",
}


def test_models_define_all_ten_tables():
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_tables_can_be_created():
    # SQLite in memory: a throwaway database, so the test needs no Postgres.
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
