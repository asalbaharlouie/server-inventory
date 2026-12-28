import asyncio
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.auth import admin_only, check_login, create_token, current_user, hash_password
from app.config import settings
from app.database import Base, Session, engine, get_db
from app.models import Server, User
from app.schemas import ServerCreate, ServerOut, ServerUpdate, Token, UserCreate, UserOut
from app.telemetry import FAILED_LOGINS, log, setup_telemetry, stop_traces


@asynccontextmanager
async def lifespan(app: FastAPI):
    """On startup, create the tables and the first admin."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with Session() as db:
        if await db.scalar(select(User).limit(1)) is None:
            password_hash = await hash_password(settings.admin_password)
            db.add(User(username=settings.admin_username, password_hash=password_hash, role="admin"))
            await db.commit()
    yield
    await engine.dispose()
    await asyncio.to_thread(stop_traces)


app = FastAPI(title="Server Inventory", lifespan=lifespan)
setup_telemetry(app)

Db = Annotated[AsyncSession, Depends(get_db)]
LOGGED_IN = [Depends(current_user)]
ADMIN = [Depends(admin_only)]
MAX_NUMBER = 2**31 - 1


@app.exception_handler(RequestValidationError)
async def bad_input(request: Request, error: RequestValidationError):
    """Say what is wrong without repeating the input, which may hold a password."""
    details = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    return JSONResponse({"detail": details}, 422)


async def save(db: AsyncSession, item):
    """Save an item, or explain why it cannot be saved."""
    db.add(item)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "This name already exists")
    except StaleDataError:
        await db.rollback()
        raise HTTPException(404, "Deleted by someone else")
    return item


async def find_server(server_id: Annotated[int, Path(ge=1, le=MAX_NUMBER)], db: Db) -> Server:
    server = await db.get(Server, server_id)
    if server is None:
        raise HTTPException(404, "Server not found")
    return server


FoundServer = Annotated[Server, Depends(find_server)]


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok"}


@app.post("/auth/login", tags=["auth"])
async def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: Db) -> Token:
    user = await check_login(db, form.username, form.password)
    if user is None:
        FAILED_LOGINS.inc()
        log.warning("login failed")
        raise HTTPException(401, "Wrong username or password")
    return Token(access_token=create_token(user.username))


@app.post("/users", tags=["users"], status_code=201, response_model=UserOut, dependencies=ADMIN)
async def create_user(data: UserCreate, db: Db):
    password_hash = await hash_password(data.password)
    return await save(db, User(username=data.username, password_hash=password_hash, role=data.role))


@app.get("/users", tags=["users"], response_model=list[UserOut], dependencies=ADMIN)
async def list_users(db: Db):
    return await db.scalars(select(User).order_by(User.id))


@app.post("/servers", tags=["servers"], status_code=201, response_model=ServerOut, dependencies=ADMIN)
async def create_server(data: ServerCreate, db: Db):
    return await save(db, Server(**data.model_dump()))


@app.get("/servers", tags=["servers"], response_model=list[ServerOut], dependencies=LOGGED_IN)
async def list_servers(
    db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_NUMBER)] = 0,
):
    return await db.scalars(select(Server).order_by(Server.id).limit(limit).offset(offset))


@app.get("/servers/{server_id}", tags=["servers"], response_model=ServerOut, dependencies=LOGGED_IN)
async def get_server(server: FoundServer):
    return server


@app.patch("/servers/{server_id}", tags=["servers"], response_model=ServerOut, dependencies=ADMIN)
async def update_server(data: ServerUpdate, server: FoundServer, db: Db):
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(server, field, value)
    return await save(db, server)


@app.delete("/servers/{server_id}", tags=["servers"], status_code=204, dependencies=ADMIN)
async def delete_server(server: FoundServer, db: Db):
    await db.delete(server)
    await db.commit()
