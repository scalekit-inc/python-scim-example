"""
Webhook Event Handlers for SCIM Operations

This module contains handlers for processing SCIM webhook events from Scalekit,
including user creation, updates, and deletions.
"""

from datetime import datetime
from flask import current_app


def handle_user_created(user_data, users_db):
    """
    Handle user_created webhook event.

    Args:
        user_data: User data from the webhook payload
        users_db: Reference to the users database
    """
    user_id = user_data.get('id')

    # Debug logging - show what we're receiving
    current_app.logger.info(f'Processing user_created webhook for user: {user_id}')
    current_app.logger.debug(f'Full user_data: {user_data}')

    # Extract name fields - in webhook payload, these are at the top level
    # given_name and family_name are direct fields, not nested in a name object
    first_name = user_data.get('given_name', user_data.get('givenName', ''))
    last_name = user_data.get('family_name', user_data.get('familyName', ''))

    # Extract roles
    roles = extract_roles_from_webhook(user_data)

    # Create user in local database
    users_db[user_id] = {
        'id': user_id,
        'email': user_data.get('email'),
        'username': user_data.get('preferred_username', user_data.get('email')),
        'first_name': first_name,
        'last_name': last_name,
        'active': user_data.get('active', True),
        'roles': roles,
        'created_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
        'updated_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
        'organization_id': user_data.get('organization_id'),
        'dp_id': user_data.get('dp_id'),
        'groups': user_data.get('groups', []),
        'custom_attributes': user_data.get('custom_attributes', {})
    }

    current_app.logger.info(f'Created user via webhook: {user_id} ({user_data.get("email")}) with roles: {roles}')


def handle_user_updated(user_data, users_db):
    """
    Handle user_updated webhook event.

    Args:
        user_data: User data from the webhook payload
        users_db: Reference to the users database
    """
    user_id = user_data.get('id')

    # Extract name fields - in webhook payload, these are at the top level
    # given_name and family_name are direct fields, not nested in a name object
    first_name = user_data.get('given_name', user_data.get('givenName', ''))
    last_name = user_data.get('family_name', user_data.get('familyName', ''))

    if user_id in users_db:
        # Update existing user
        users_db[user_id].update({
            'email': user_data.get('email'),
            'username': user_data.get('preferred_username', user_data.get('email')),
            'first_name': first_name,
            'last_name': last_name,
            'active': user_data.get('active', True),
            'roles': extract_roles_from_webhook(user_data),
            'updated_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
            'groups': user_data.get('groups', []),
            'custom_attributes': user_data.get('custom_attributes', {})
        })

        current_app.logger.info(f'Updated user via webhook: {user_id} ({user_data.get("email")})')
    else:
        # User doesn't exist, create it
        current_app.logger.warning(f'User {user_id} not found for update, creating instead')
        handle_user_created(user_data, users_db)


def handle_user_deleted(user_data, users_db):
    """
    Handle user_deleted webhook event.

    Args:
        user_data: User data from the webhook payload
        users_db: Reference to the users database
    """
    user_id = user_data.get('id')

    if user_id in users_db:
        # Remove user from local database
        deleted_user = users_db.pop(user_id)
        current_app.logger.info(f'Deleted user via webhook: {user_id} ({deleted_user.get("email")})')
    else:
        current_app.logger.warning(f'User {user_id} not found for deletion')


def extract_roles_from_webhook(user_data):
    """
    Extract roles from user data (from webhook payload).

    Scalekit automatically performs Group-based Role Mapping before sending
    the user data, so we just need to read the roles array directly.

    Args:
        user_data: User data from the webhook

    Returns:
        list: List of role names
    """
    # Get roles array directly - Scalekit does group-to-role mapping for us
    # Roles format: [{"role_name": "billing_admin"}, ...]
    roles = user_data.get('roles', [])

    # Debug logging
    current_app.logger.info(f'Extracting roles from webhook data. Roles array: {roles}')

    extracted_roles = []

    if roles and len(roles) > 0:
        # Extract role_name from each role object
        for role in roles:
            if isinstance(role, dict) and 'role_name' in role:
                extracted_roles.append(role['role_name'])
            elif isinstance(role, str):
                # Fallback if it's a simple string
                extracted_roles.append(role)
            else:
                current_app.logger.warning(f'Unexpected role format: {type(role)} - {role}')

    if extracted_roles:
        current_app.logger.info(f'Extracted roles: {extracted_roles}')
        return extracted_roles

    # Default role if no roles are present
    current_app.logger.info('No roles found, defaulting to [User]')
    return ['User']


def extract_roles_from_api_user(user):
    """
    Extract roles from Scalekit user object (from API).

    Scalekit automatically performs Group-based Role Mapping before returning
    the user data, so we just need to read the roles array directly.

    Args:
        user: User object from Scalekit API (gRPC)

    Returns:
        list: List of role names
    """
    # Get roles array directly - Scalekit does group-to-role mapping for us
    # Roles format: [Role(role_name="billing_admin"), ...]
    extracted_roles = []

    if hasattr(user, 'roles') and user.roles:
        roles_list = list(user.roles)
        current_app.logger.info(f'Extracting roles from API user. Roles count: {len(roles_list)}')

        for role in roles_list:
            current_app.logger.info(f'Role type: {type(role)}, value: {role}')

            # Extract role_name from the role object
            if hasattr(role, 'role_name'):
                role_name = role.role_name
                current_app.logger.info(f'Extracted role from role_name field: {role_name}')
                extracted_roles.append(role_name)
            elif isinstance(role, str):
                # Fallback if it's a simple string
                current_app.logger.info(f'Role is a string: {role}')
                extracted_roles.append(role)
            else:
                current_app.logger.warning(f'Unexpected role format. Attributes: {dir(role)}')

    if extracted_roles:
        current_app.logger.info(f'Extracted roles: {extracted_roles}')
        return extracted_roles

    # Default role if no roles are present
    current_app.logger.info('No roles found in API user, defaulting to [User]')
    return ['User']

"""
This is an additional utility function for webhook signature verification
This not used in the above handlers but provided for completeness.
"""
def verify_webhook_signature(payload, signature, secret):
    """
    Verify the webhook signature to ensure the request is from Scalekit.

    Args:
        payload: The raw request body
        signature: The signature from the webhook header
        secret: The webhook secret from Scalekit

    Returns:
        bool: True if signature is valid, False otherwise
    """
    if not secret:
        app.logger.warning('Webhook secret not configured')
        return False

    # Scalekit uses HMAC SHA256 for webhook signatures
    expected_signature = hmac.new(
        secret.encode('utf-8'),
        payload,
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected_signature, signature)
