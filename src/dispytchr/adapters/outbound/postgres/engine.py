from sqlalchemy import Engine, create_engine


def make_engine(database_url: str) -> Engine:
    """Engine for a `postgresql+psycopg://` URL. Does not connect until first used."""
    return create_engine(database_url, pool_pre_ping=True)
