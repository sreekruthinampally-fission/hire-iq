from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status

from app.enums import UserRole


@dataclass(frozen=True)
class AuthenticatedUser:
    role: UserRole
    name: str | None = None
    email: str | None = None

    @property
    def display_name(self) -> str:
        return self.name or self.email or self.role.value


def get_current_user(
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_user_name: str | None = Header(default=None, alias="X-User-Name"),
    x_user_email: str | None = Header(default=None, alias="X-User-Email"),
) -> AuthenticatedUser:
    if not x_user_role or not x_user_role.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required. Provide the X-User-Role header.",
        )

    try:
        role = UserRole(x_user_role.strip().lower())
    except ValueError as exc:
        allowed_roles = ", ".join(member.value for member in UserRole)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid X-User-Role header. Supported roles: {allowed_roles}.",
        ) from exc

    name = x_user_name.strip() if x_user_name and x_user_name.strip() else None
    email = x_user_email.strip() if x_user_email and x_user_email.strip() else None
    return AuthenticatedUser(role=role, name=name, email=email)


def require_roles(*allowed_roles: UserRole) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            allowed_values = ", ".join(role.value for role in allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of the following roles: {allowed_values}.",
            )
        return user

    return dependency
