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


class TokenPayload(BaseModel):
    sub: str               # user_id (e.g., ADM0000001)
    email: str | None = None
    roles: list[str] = []  # e.g., ["org:admin", "procurement:admin"]
