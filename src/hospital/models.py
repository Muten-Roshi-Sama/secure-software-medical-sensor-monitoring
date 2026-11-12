# src/hospital/models.py
from typing import Optional, List
from datetime import datetime, timezone
from sqlmodel import Field, Relationship, SQLModel


'''
USERS :
    - can be Patients / Doctors / Researcher


SENSOR :
    - holds the sensorID, type and measurement table.

MEASUREMENT :
    - Holds the data stream of sensors.

DoctorPatientLink :
    - Which patients belong to which doctor.
    - A doctor can have many patients, and a patient can have many doctors.


AnonymMeasurement :
    - Aggregates sensor measurements.
    - Removes any patient or sensor ID.


'''


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    role: str = Field(index=True)
    password_hash: str
    
    sensors: List["Sensor"] = Relationship(back_populates="patient")

class Sensor(SQLModel, table=True):
    __tablename__ = "sensors"

    id: Optional[int] = Field(default=None, primary_key=True)
    sensor_uuid: str = Field(unique=True, index=True)
    sensor_type: str
    patient_id: int = Field(foreign_key="users.id")
    
    patient: Optional[User] = Relationship(back_populates="sensors")
    measurements: List["Measurement"] = Relationship(back_populates="sensor")

class SensorReplayState(SQLModel, table=True):
    __tablename__ = "sensor_replay_state"

    sensor_id: int = Field(foreign_key="sensors.id", primary_key=True)
    last_counter: int = Field(default=0, ge=0, le=2**63 - 1)
    key_fingerprint: str = Field(min_length=64, max_length=64)


class DoctorPatientLink(SQLModel, table=True):
    __tablename__ = "doctor_patient_list"

    doctor_id: int = Field(foreign_key="users.id", primary_key=True)
    patient_id: int = Field(foreign_key="users.id", primary_key=True)

class Measurement(SQLModel, table=True):
    __tablename__ = "measurements"

    id: Optional[int] = Field(default=None, primary_key=True)
    sensor_id: int = Field(foreign_key="sensors.id")
    value: str
    # Notice the type hint is just 'datetime' (the class), and the default uses timezone.utc
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
    sensor: Optional[Sensor] = Relationship(back_populates="measurements")

class AnonymMeasurement(SQLModel, table=True):
    __tablename__ = "anonym_measurements"

    id: Optional[int] = Field(default=None, primary_key=True)
    sensor_type: str
    value: str
    # Same fix here
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditLog(SQLModel, table=True):
    __tablename__ = "audit_log"

    id: Optional[int] = Field(default=None, primary_key=True)
    timestamp: str = Field(index=True)             # ISO 8601 UTC timestamp
    actor_id: Optional[int] = Field(default=None, foreign_key="users.id")
    actor_username: str                            # non-null for failed logins too
    action: str = Field(index=True)                # e.g. "login", "read_measurements"
    resource_type: Optional[str] = None            # e.g. "patient", "measurement"
    resource_id: Optional[int] = None
    result: str                                    # "success" | "denied" | "failure"
    details: Optional[str] = None
    prev_hash: str
    entry_hash: str = Field(unique=True)           # Reject duplicate entry hashes.
