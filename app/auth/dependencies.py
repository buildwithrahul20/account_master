from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.config import settings
from app.auth.schemas import TokenPayload

security = HTTPBearer()


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> TokenPayload:
    token = credentials.credentials
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return TokenPayload(
            sub=payload["sub"],
            email=payload.get("email"),
            roles=payload.get("roles", []),
            employee_id=payload.get("employee_id"),
            name=payload.get("name"),
            designation=payload.get("designation"),
            department=payload.get("department"),
            cost_center_id=payload.get("cost_center_id"),
            region=payload.get("region"),
        )
    except (JWTError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )


async def require_account_manager(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> TokenPayload:
    """Reject any token that was not issued by this service for an Account Manager."""
    token = credentials.credentials
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    designation: str | None = payload.get("designation")
    if not (designation and designation.strip().lower().replace("_", " ") == "account manager"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted to Account Managers only",
        )

    return TokenPayload(
        sub=payload["sub"],
        email=payload.get("email"),
        roles=payload.get("roles", []),
        employee_id=payload.get("employee_id"),
        name=payload.get("name"),
        designation=designation,
        department=payload.get("department"),
        cost_center_id=payload.get("cost_center_id"),
        region=payload.get("region"),
    )


def require_role(*allowed_roles: str):
    """Authorize the request if the user holds any of `allowed_roles`,
    or `org:admin` (system-wide wildcard).

    Roles are namespaced: `module:role` (e.g., `org:ae`, `procurement:vendor`).
    """
    async def role_checker(user: TokenPayload = Depends(get_current_user)) -> TokenPayload:
        if "org:admin" in user.roles:
            return user
        if any(role in user.roles for role in allowed_roles):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Insufficient role for this action",
                "required": list(allowed_roles),
                "actual": user.roles,
            },
        )
    return role_checker
