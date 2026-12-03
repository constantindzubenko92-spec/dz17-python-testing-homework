"""REST API управління користувачами з окремою SQLite-базою для кожного застосунку."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path as FilePath
import sqlite3
from typing import Annotated

from fastapi import FastAPI, HTTPException, Path, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, field_validator

UserId = Annotated[int, Path(gt=0, le=2**63 - 1)]
UserName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class UserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: UserName
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.casefold()


class UserOutput(BaseModel):
    id: int
    name: str
    email: EmailStr


def create_app(database_path: str | FilePath = "users.sqlite3") -> FastAPI:
    """Створює API, прив'язаний до вказаного SQLite-файлу."""

    @contextmanager
    def connect() -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(database_path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        with connect() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE
                )
                """
            )
        yield

    app = FastAPI(title="Users API", lifespan=lifespan)

    @app.post("/users", response_model=UserOutput, status_code=status.HTTP_201_CREATED)
    def create_user(user: UserInput) -> dict[str, object]:
        try:
            with connect() as db:
                row = db.execute(
                    "INSERT INTO users (name, email) VALUES (?, ?) RETURNING id, name, email",
                    (user.name, user.email),
                ).fetchone()
                return dict(row)
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Email already registered") from error

    @app.get("/users", response_model=list[UserOutput])
    def list_users() -> list[dict[str, object]]:
        with connect() as db:
            rows = db.execute("SELECT id, name, email FROM users ORDER BY id").fetchall()
            return [dict(row) for row in rows]

    @app.get("/users/{id}", response_model=UserOutput)
    def get_user(id: UserId) -> dict[str, object]:
        with connect() as db:
            row = db.execute("SELECT id, name, email FROM users WHERE id = ?", (id,)).fetchone()
            if row is None:
                raise HTTPException(404, "User not found")
            return dict(row)

    @app.put("/users/{id}", response_model=UserOutput)
    def update_user(id: UserId, user: UserInput) -> dict[str, object]:
        try:
            with connect() as db:
                row = db.execute(
                    "UPDATE users SET name = ?, email = ? WHERE id = ? RETURNING id, name, email",
                    (user.name, user.email, id),
                ).fetchone()
                if row is None:
                    raise HTTPException(404, "User not found")
                return dict(row)
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Email already registered") from error

    @app.delete("/users/{id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_user(id: UserId) -> Response:
        with connect() as db:
            deleted = db.execute("DELETE FROM users WHERE id = ?", (id,)).rowcount
            if deleted == 0:
                raise HTTPException(404, "User not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return app


app = create_app()
