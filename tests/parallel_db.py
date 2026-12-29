"""Parallel runs (W8-22): `uv run pytest -n 4` gives every worker a database of its own.

Many tests commit, and some rebuild the database, so two workers can't share one. The controller
(the pytest you started) loads the source data once into a fresh database, each worker copies it, and
all of them are dropped at the end. The database in DATABASE_URL is only used to connect.

Without -n nothing here runs: tests use the database in DATABASE_URL, as before.
"""

import os
from contextlib import redirect_stdout

from sqlalchemy import create_engine, make_url, text

from delivery_assurance import index_docs, rebuild
from delivery_assurance.db import get_engine

PREFIX = "pytest_parallel_"     # then the controller's process ID, so runs in other worktrees don't clash
LOADED = {}                     # the controller's: the admin URL and the name of the loaded database


def run_sql(url, *statements: str) -> list:
    """CREATE and DROP DATABASE can't run inside a transaction, hence AUTOCOMMIT."""
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        rows = [conn.execute(text(s)) for s in statements]
        found = [r.scalars().all() for r in rows if r.returns_rows]
    engine.dispose()
    return found[0] if found else []


def drop(url, wanted) -> None:
    names = run_sql(url, f"SELECT datname FROM pg_database WHERE starts_with(datname, '{PREFIX}')")
    for name in names:
        if wanted(int(name.removeprefix(PREFIX).split("_")[0])):
            run_sql(url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def dead(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


def use(url, name: str) -> None:
    os.environ["DATABASE_URL"] = url.set(database=name).render_as_string(hide_password=False)


def pytest_configure(config) -> None:
    worker = getattr(config, "workerinput", None)
    if worker:                                             # DATABASE_URL is the controller's loaded database
        loaded = get_engine().url
        mine = f"{loaded.database}_{worker['workerid']}"
        run_sql(loaded.set(database="postgres"), f'CREATE DATABASE "{mine}" TEMPLATE "{loaded.database}"')
        use(loaded, mine)
    elif config.getoption("numprocesses", None) and not config.option.collectonly:
        url = get_engine().url
        name = f"{PREFIX}{os.getpid()}"
        drop(url, dead)                                    # left by a run that was killed
        LOADED.update(url=url, name=name)
        # template0: Postgres won't copy the default, template1, after an upgrade of the system's sorting rules
        run_sql(url, f'CREATE DATABASE "{name}" TEMPLATE template0')
        use(url, name)
        with open(os.devnull, "w") as quiet, redirect_stdout(quiet):
            rebuild.main()
            index_docs.main()


def pytest_unconfigure(config) -> None:
    if LOADED:
        drop(LOADED["url"], lambda pid: pid == os.getpid())
