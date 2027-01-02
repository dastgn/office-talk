import os

import pytest
from alembic.config import Config
from sqlalchemy import make_url

from tests.database import require_test_database, to_test_url


@pytest.mark.parametrize(
    "address",
    [
        "postgresql+psycopg://u:p@db:5432/officetalk",
        "postgresql+psycopg://u:p@db:5432",
        "postgresql+psycopg://u:p@db:5432/officetalk?dbname=officetalk",
        "postgresql+psycopg://u:p@db:5432/officetalk?dbname=a&dbname=officetalk",
        "postgresql+psycopg://u:p@db:5432/officetalk_test?sslmode=require&dbname=officetalk",
    ],
)
def test_address_always_opens_the_test_database(address: str) -> None:
    url = to_test_url(address)

    # What the driver is really given, after any ?parameters are applied.
    _, connect_args = url.get_dialect()().create_connect_args(url)
    assert connect_args["dbname"] == "officetalk_test"


def test_refuses_any_other_database(alembic_config: Config) -> None:
    # "postgres" exists on every server. The check only asks for its name.
    test_url = make_url(os.environ["DATABASE_URL"])
    plain = test_url.set(database="postgres")
    # The name looks right, but the parameter sends it somewhere else.
    disguised = test_url.update_query_dict({"dbname": "postgres"})
    assert disguised.database == "officetalk_test"

    for url in (plain, disguised):
        with pytest.raises(RuntimeError, match="Refusing to run"):
            require_test_database(url.render_as_string(hide_password=False))
