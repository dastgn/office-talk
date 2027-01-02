"""Makes sure the tests can only ever delete the officetalk_test database."""

from sqlalchemy import URL, create_engine, make_url, text

TEST_DATABASE = "officetalk_test"


def to_test_url(database_url: str) -> URL:
    """The same server, but always the test database."""
    # A ?dbname= parameter would override the database name, so it has to go.
    return make_url(database_url).set(database=TEST_DATABASE).difference_update_query(["dbname"])


def require_test_database(database_url: str) -> None:
    """Ask the server which database this address really opens; stop if it's the wrong one."""
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            name = connection.scalar(text("SELECT current_database()"))
    finally:
        engine.dispose()
    if name != TEST_DATABASE:
        raise RuntimeError(f"Refusing to run: tests would delete data in {name!r}")
