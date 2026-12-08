from enum import StrEnum


class Role(StrEnum):
    moderator = "moderator"
    admin = "admin"


_MODERATOR = frozenset({"proposal.view", "proposal.note", "registration.view"})
_ADMIN = _MODERATOR | frozenset(
    {
        "proposal.decide",
        "proposal.notify",
        "proposal.view_contact",
        "event.manage",
        "cfp.manage",
        "registration.export",
        "announcement.send",
        "staff.manage",
        "audit.view",
    }
)

PERMISSIONS: dict[Role, frozenset[str]] = {Role.moderator: _MODERATOR, Role.admin: _ADMIN}


def has_permission(role: Role, perm: str) -> bool:
    return perm in PERMISSIONS.get(role, frozenset())
