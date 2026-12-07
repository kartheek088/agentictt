import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.seed import seed_database


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_timetable.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    seed_database(db)
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def placement_db(tmp_path):
    from backend.placement.database import PlacementBase
    import backend.placement.models  # noqa: F401

    db_file = tmp_path / "test_placement.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    PlacementBase.metadata.create_all(bind=engine)
    TestingPlacementSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingPlacementSession()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()
