"""Engine y sesiones asíncronas de SQLAlchemy 2.0 con asyncpg."""
import logging
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

logger = logging.getLogger(__name__)

engine: AsyncEngine = create_async_engine(
    settings.DATABASE_URL,
    pool_size=settings.DB_POOL_SIZE,          # 20 conexiones persistentes
    max_overflow=settings.DB_MAX_OVERFLOW,    # +10 temporales bajo picos
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_recycle=settings.DB_POOL_RECYCLE,
    pool_pre_ping=True,
    echo=settings.DB_ECHO,
    hide_parameters=True,                     # los parámetros SQL no aparecen en logs de error
    # Neon con pgbouncer ("-pooler" en el host) no admite sentencias preparadas con nombre de asyncpg.
    connect_args={"statement_cache_size": 0, "prepared_statement_cache_size": 0}
    if "-pooler." in settings.DATABASE_URL else {},
)

SessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependencia FastAPI: una ``AsyncSession`` por petición."""
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Crea tablas e índices (incluido el GIN) si no existen."""
    from app.models import Base  # importa los modelos y registra la metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Esquema de base de datos verificado.")


async def dispose_engine() -> None:
    await engine.dispose()
