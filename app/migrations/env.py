from logging.config import fileConfig

from alembic import context

from auth.database import Base, engine, SQLALCHEMY_DATABASE_URL

# every model has to be imported here so autogenerate can see it
from users.models import User
from scans.models import Repo, Scan, Finding, Explanation
from problems.models import Problem, Submission

config = context.config

# disable_existing_loggers=False so running this on app startup doesnt kill the uvicorn logs
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=SQLALCHEMY_DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,  # lets sqlite handle ALTER TABLE for local testing
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
