from app.core.config import Settings


def test_database_url_uses_the_installed_driver():
    for given in ("postgresql://u:p@host/db?sslmode=require", "postgres://u:p@host/db?sslmode=require"):
        assert Settings(database_url=given).database_url == "postgresql+psycopg2://u:p@host/db?sslmode=require"
