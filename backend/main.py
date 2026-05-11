from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware  # 👈 ДОБАВИТЬ ЭТОТ ИМПОРТ
from pydantic import BaseModel, EmailStr
from enum import Enum
from passlib.context import CryptContext
from datetime import datetime, timedelta
import asyncpg


app = FastAPI()

# =========================
# CORS MIDDLEWARE (ДОБАВЛЕНО)
# =========================

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # В开发е можно "*", в продакшене укажите конкретные домены
    allow_credentials=True,
    allow_methods=["*"],  # Разрешаем все HTTP методы (GET, POST, PATCH, DELETE, OPTIONS)
    allow_headers=["*"],  # Разрешаем все заголовки
)

# Более безопасный вариант для продакшена (пример):
# allow_origins=["https://your-frontend-domain.com", "http://localhost:3000"],


# =========================
# DATABASE
# =========================

DATABASE_CONFIG = {
    "host": "localhost",
    "port": 5434,
    "user": "postgres",
    "password": "1234",
    "database": "coursework",
    "min_size": 1,
    "max_size": 10
}

db_pool = None

pwd_context = CryptContext(
    schemes=["argon2"],
    deprecated="auto"
)

# =========================
# ENUMS
# =========================

class UserRole(str, Enum):
    user = "user"
    station_owner = "station_owner"
    admin = "admin"


class StationStatus(str, Enum):
    working = "working"
    maintenance = "maintenance"
    blocked = "blocked"


class BookingStatus(str, Enum):
    pending = "pending"
    confirmed = "confirmed"
    charging = "charging"
    completed = "completed"
    cancelled = "cancelled"


# =========================
# DTOs
# =========================

class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str
    role: UserRole = UserRole.user


class StationCreate(BaseModel):
    name: str
    address: str
    owner_id: int
    connector_name: str
    connector_number: int
    price_per_kwh: float
    status: StationStatus = StationStatus.working


class BookingCreate(BaseModel):
    user_id: int
    station_connector_id: int
    start_time: datetime
    end_time: datetime


class BookingStatusUpdate(BaseModel):
    status: BookingStatus


# =========================
# STARTUP / SHUTDOWN
# =========================

@app.on_event("startup")
async def startup():
    global db_pool

    db_pool = await asyncpg.create_pool(**DATABASE_CONFIG)

    print("✅ Database connected")


@app.on_event("shutdown")
async def shutdown():
    global db_pool

    if db_pool:
        await db_pool.close()
        print("❌ Database disconnected")


# =========================
# USERS
# =========================

@app.post("/users")
async def create_user(user: UserCreate):

    if len(user.password.encode("utf-8")) > 72:
        raise HTTPException(
            status_code=400,
            detail="Password too long (max 72 bytes)"
        )

    hashed_password = pwd_context.hash(user.password)

    async with db_pool.acquire() as connection:

        existing_user = await connection.fetchrow(
            "SELECT id FROM users WHERE email = $1",
            user.email
        )

        if existing_user:
            raise HTTPException(
                status_code=400,
                detail="Email already exists"
            )

        created_user = await connection.fetchrow(
            """
            INSERT INTO users (
                full_name,
                email,
                password_hash,
                role
            )
            VALUES ($1, $2, $3, $4)
            RETURNING id, full_name, email, role
            """,
            user.full_name,
            user.email,
            hashed_password,
            user.role.value
        )

    return dict(created_user)


# =========================
# STATIONS
# =========================

@app.post("/stations")
async def create_station(station: StationCreate):

    async with db_pool.acquire() as connection:

        async with connection.transaction():

            connector_type_id = await connection.fetchval(
                """
                SELECT id
                FROM connector_types
                WHERE name = $1
                """,
                station.connector_name
            )

            if not connector_type_id:
                raise HTTPException(
                    status_code=404,
                    detail="Connector type not found"
                )

            station_id = await connection.fetchval(
                """
                INSERT INTO stations (
                    name,
                    address,
                    owner_id,
                    status
                )
                VALUES ($1, $2, $3, $4)
                RETURNING id
                """,
                station.name,
                station.address,
                station.owner_id,
                station.status.value
            )

            await connection.execute(
                """
                INSERT INTO station_connectors (
                    station_id,
                    connector_type_id,
                    connector_number,
                    price_per_kwh
                )
                VALUES ($1, $2, $3, $4)
                """,
                station_id,
                connector_type_id,
                station.connector_number,
                station.price_per_kwh
            )

    return {
        "message": "Station created successfully",
        "station_id": station_id
    }


@app.get("/stations")
async def get_stations():

    async with db_pool.acquire() as connection:

        rows = await connection.fetch(
            """
            SELECT
                s.id,
                s.name,
                s.address,
                s.status,
                sc.id AS connector_id,
                sc.connector_number,
                sc.price_per_kwh,
                ct.name AS connector_type,
                ct.max_power_kw
            FROM stations s
            JOIN station_connectors sc
                ON s.id = sc.station_id
            JOIN connector_types ct
                ON sc.connector_type_id = ct.id
            """
        )

    return [dict(row) for row in rows]


# =========================
# AVAILABLE CONNECTORS
# =========================

@app.get("/available-connectors")
async def get_available_connectors(
    start_time: datetime,
    end_time: datetime,
    connector_type: str | None = None
):

    async with db_pool.acquire() as connection:

        query = """
        SELECT
            sc.id,
            s.name AS station_name,
            s.address,
            sc.connector_number,
            sc.price_per_kwh,
            ct.name AS connector_type
        FROM station_connectors sc
        JOIN stations s
            ON sc.station_id = s.id
        JOIN connector_types ct
            ON sc.connector_type_id = ct.id
        WHERE s.status = 'working'
        """

        params = []

        if connector_type:
            query += " AND ct.name = $1"
            params.append(connector_type)

        query += f"""
        AND sc.id NOT IN (
            SELECT station_connector_id
            FROM bookings
            WHERE status IN (
                'pending',
                'confirmed',
                'charging'
            )
            AND (
                start_time,
                end_time
            ) OVERLAPS (
                ${len(params)+1},
                ${len(params)+2}
            )
        )
        """

        params.extend([start_time, end_time])

        rows = await connection.fetch(query, *params)

    return [dict(row) for row in rows]


# =========================
# AVAILABLE SLOTS
# =========================

@app.get("/available-slots")
async def get_available_slots(
    station_id: int,
    start_time: datetime,
    end_time: datetime,
    connector_type: str | None = None
):

    if end_time <= start_time:
        raise HTTPException(
            status_code=400,
            detail="End time must be greater than start time"
        )

    if start_time <= datetime.utcnow():
        raise HTTPException(
            status_code=400,
            detail="Cannot check past time"
        )

    async with db_pool.acquire() as connection:

        query = """
        SELECT
            sc.id AS connector_id,

            s.id AS station_id,
            s.name AS station_name,
            s.address,

            sc.connector_number,
            sc.price_per_kwh,

            ct.name AS connector_type,
            ct.max_power_kw

        FROM station_connectors sc

        JOIN stations s
            ON sc.station_id = s.id

        JOIN connector_types ct
            ON sc.connector_type_id = ct.id

        WHERE s.id = $1
        AND s.status = 'working'
        """

        params = [station_id]

        # FILTER BY CONNECTOR TYPE
        if connector_type:
            query += f" AND ct.name = ${len(params)+1}"
            params.append(connector_type)

        # EXCLUDE BUSY CONNECTORS
        query += f"""
        AND sc.id NOT IN (

            SELECT station_connector_id

            FROM bookings

            WHERE status IN (
                'pending',
                'confirmed',
                'charging'
            )

            AND (
                start_time,
                end_time
            ) OVERLAPS (
                ${len(params)+1},
                ${len(params)+2}
            )
        )
        """

        params.extend([
            start_time,
            end_time
        ])

        rows = await connection.fetch(
            query,
            *params
        )

    return {
        "station_id": station_id,
        "start_time": start_time,
        "end_time": end_time,
        "available_slots": [
            dict(row) for row in rows
        ]
    }



# =========================
# BOOKINGS
# =========================

@app.post("/bookings")
async def create_booking(data: BookingCreate):

    if data.end_time <= data.start_time:
        raise HTTPException(
            status_code=400,
            detail="End time must be greater than start time"
        )

    if data.start_time <= datetime.utcnow():
        raise HTTPException(
            status_code=400,
            detail="Cannot book past time"
        )

    async with db_pool.acquire() as connection:

        async with connection.transaction():

            connector = await connection.fetchrow(
                """
                SELECT *
                FROM station_connectors
                WHERE id = $1
                """,
                data.station_connector_id
            )

            if not connector:
                raise HTTPException(
                    status_code=404,
                    detail="Connector not found"
                )

            overlapping_booking = await connection.fetchrow(
                """
                SELECT *
                FROM bookings
                WHERE station_connector_id = $1
                AND status IN (
                    'pending',
                    'confirmed',
                    'charging'
                )
                AND (
                    start_time,
                    end_time
                ) OVERLAPS (
                    $2,
                    $3
                )
                """,
                data.station_connector_id,
                data.start_time,
                data.end_time
            )

            if overlapping_booking:
                raise HTTPException(
                    status_code=400,
                    detail="Time interval already booked"
                )

            expires_at = datetime.utcnow() + timedelta(minutes=15)

            booking = await connection.fetchrow(
                """
                INSERT INTO bookings (
                    user_id,
                    station_connector_id,
                    start_time,
                    end_time,
                    status,
                    created_at,
                    expires_at
                )
                VALUES (
                    $1,
                    $2,
                    $3,
                    $4,
                    $5,
                    NOW(),
                    $6
                )
                RETURNING *
                """,
                data.user_id,
                data.station_connector_id,
                data.start_time,
                data.end_time,
                BookingStatus.pending.value,
                expires_at
            )

    return {
        "message": "Booking created successfully",
        "booking": dict(booking)
    }


@app.get("/bookings")
async def get_bookings():

    async with db_pool.acquire() as connection:

        rows = await connection.fetch(
            """
            SELECT
                b.id,
                b.status,
                b.start_time,
                b.end_time,
                b.created_at,
                b.expires_at,

                u.full_name,
                u.email,

                s.name AS station_name,
                s.address,

                sc.connector_number,

                ct.name AS connector_type

            FROM bookings b

            JOIN users u
                ON b.user_id = u.id

            JOIN station_connectors sc
                ON b.station_connector_id = sc.id

            JOIN stations s
                ON sc.station_id = s.id

            JOIN connector_types ct
                ON sc.connector_type_id = ct.id

            ORDER BY b.created_at DESC
            """
        )

    return [dict(row) for row in rows]


@app.patch("/bookings/{booking_id}/cancel")
async def cancel_booking(booking_id: int):

    async with db_pool.acquire() as connection:

        booking = await connection.fetchrow(
            """
            SELECT *
            FROM bookings
            WHERE id = $1
            """,
            booking_id
        )

        if not booking:
            raise HTTPException(
                status_code=404,
                detail="Booking not found"
            )

        if booking["status"] == "cancelled":
            raise HTTPException(
                status_code=400,
                detail="Booking already cancelled"
            )

        await connection.execute(
            """
            UPDATE bookings
            SET status = 'cancelled'
            WHERE id = $1
            """,
            booking_id
        )

    return {
        "message": "Booking cancelled successfully"
    }


@app.patch("/bookings/{booking_id}/status")
async def update_booking_status(
    booking_id: int,
    data: BookingStatusUpdate
):

    async with db_pool.acquire() as connection:

        booking = await connection.fetchrow(
            """
            SELECT *
            FROM bookings
            WHERE id = $1
            """,
            booking_id
        )

        if not booking:
            raise HTTPException(
                status_code=404,
                detail="Booking not found"
            )

        await connection.execute(
            """
            UPDATE bookings
            SET status = $1
            WHERE id = $2
            """,
            data.status.value,
            booking_id
        )

    return {
        "message": "Booking status updated",
        "new_status": data.status.value
    }


# ========================
# CONNECTOR TYPES
# ========================

@app.get("/connector_types")
async def get_connector_types():

    async with db_pool.acquire() as connection:

        rows = await connection.fetch(
            """
            SELECT  name
            FROM connector_types
            """
        )

    return [dict(row) for row in rows]

@app.get("/power")
async def get_power():
    async with db_pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT max_power_kw FROM connector_types
            """
        )
    return [dict(row) for row in rows]