from ipaddress import ip_address
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

# PostgreSQL cannot store the zero byte in text.
NO_ZERO_BYTE = r"^[^\x00]*$"


def check_ip(value: str) -> str:
    return str(ip_address(value))


Name = Annotated[str, Field(min_length=1, max_length=100, pattern=NO_ZERO_BYTE)]
Ip = Annotated[str, Field(max_length=45, pattern=r"^[0-9a-fA-F:.]+$"), AfterValidator(check_ip)]
Environment = Literal["production", "test"]
Status = Literal["active", "maintenance", "off"]
Description = Annotated[str, Field(max_length=500, pattern=NO_ZERO_BYTE)]
Role = Literal["admin", "viewer"]


class ServerCreate(BaseModel):
    name: Name
    ip: Ip
    environment: Environment = "test"
    status: Status = "active"
    description: Description = ""


class ServerUpdate(BaseModel):
    """Every field is optional: only the fields that are sent change."""

    name: Name = None
    ip: Ip = None
    environment: Environment = None
    status: Status = None
    description: Description = None


class ServerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    ip: str
    environment: str
    status: str
    description: str


class UserCreate(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=50, pattern=NO_ZERO_BYTE)]
    password: Annotated[str, Field(min_length=8, max_length=128)]
    role: Role = "viewer"


class UserOut(BaseModel):
    """The password hash is left out on purpose."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
