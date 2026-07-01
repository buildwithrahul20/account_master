from pydantic import BaseModel


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    name: str | None = None
    role: str | None = None
    region: str | None = None
    designation: str | None = None
    department: str | None = None
    employee_code: str | None = None


class TokenPayload(BaseModel):
    sub: str                        # employee_code
    email: str | None = None
    roles: list[str] = []           # e.g., ["org:admin", "accounts:manager"]
    employee_id: int | None = None
    name: str | None = None
    role: str | None = None         # e.g., "ACCOUNT_MANAGER"
    designation: str | None = None
    department: str | None = None
    cost_center_id: int | None = None
    region: str | None = None
