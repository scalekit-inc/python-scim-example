"""
Handlers package for SCIM webhook and sync operations.
"""

from .webhook_handlers import (
    handle_user_created,
    handle_user_updated,
    handle_user_deleted,
    extract_roles_from_webhook,
    extract_roles_from_api_user,
)

__all__ = [
    'handle_user_created',
    'handle_user_updated',
    'handle_user_deleted',
]