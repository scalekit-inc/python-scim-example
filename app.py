"""
Scalekit SCIM Integration Example Application

This Flask application demonstrates how to integrate Scalekit's SCIM functionality
into a B2B application. It includes:
1. A users page displaying users from an in-memory database
2. A SCIM settings page with embedded Scalekit Admin Portal
3. Webhook endpoint to receive and process SCIM events
"""

import os
import hmac
import hashlib
import json
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from scalekit import ScalekitClient
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Initialize Flask app
app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')

# Initialize Scalekit client
scalekit_client = ScalekitClient(
    env_url=os.getenv('SCALEKIT_ENVIRONMENT_URL'),
    client_id=os.getenv('SCALEKIT_CLIENT_ID'),
    client_secret=os.getenv('SCALEKIT_CLIENT_SECRET')
)

# In-memory database for users
# In a production app, this would be a real database
users_db = {
    'user_1': {
        'id': 'user_1',
        'email': 'john.doe@example.com',
        'username': 'john.doe',
        'first_name': 'John',
        'last_name': 'Doe',
        'active': True,
        'role': 'Admin',
        'created_at': '2024-01-15T10:30:00Z',
        'updated_at': '2024-01-15T10:30:00Z',
        'organization_id': 'org_12345'
    },
    'user_2': {
        'id': 'user_2',
        'email': 'jane.smith@example.com',
        'username': 'jane.smith',
        'first_name': 'Jane',
        'last_name': 'Smith',
        'active': True,
        'role': 'User',
        'created_at': '2024-01-16T14:20:00Z',
        'updated_at': '2024-01-16T14:20:00Z',
        'organization_id': 'org_12345'
    }
}

# Helper function to get current user's org_id
# In a real application, this would come from the authenticated session
def get_current_org_id():
    """Get the organization ID for the current logged-in user."""
    # For demonstration purposes, using a default org_id
    # In production, this would come from the authenticated user's session
    return session.get('org_id', os.getenv('DEFAULT_ORG_ID', 'org_12345'))


def perform_user_sync(org_id):
    """
    Sync users from Scalekit directory to local database.

    Args:
        org_id: Organization ID to sync users for

    Returns:
        int: Number of users synced

    Raises:
        Exception: If sync fails
    """
    # First, get the directories for this organization
    directories_result = scalekit_client.directory.list_directories(
        organization_id=org_id
    )

    # Handle gRPC response tuple (response, metadata)
    if isinstance(directories_result, tuple):
        directories_response = directories_result[0]
    else:
        directories_response = directories_result

    # Extract directories list from response
    directories_list = []
    if hasattr(directories_response, 'directories'):
        # Convert gRPC repeated field to list
        for d in directories_response.directories:
            directories_list.append(d)

    # Check if there are any directories
    if not directories_list:
        app.logger.info('No directories found for this organization')
        return 0

    # Get the first directory (most organizations have one directory)
    directory = directories_list[0]
    directory_id = directory.id

    # Fetch all users from the directory with pagination support
    all_users = []
    page_token = None

    while True:
        # Fetch users from Scalekit API
        if page_token:
            users_result = scalekit_client.directory.list_directory_users(
                directory_id=directory_id,
                organization_id=org_id,
                page_size=30,
                page_token=page_token,
                include_detail=True
            )
        else:
            users_result = scalekit_client.directory.list_directory_users(
                directory_id=directory_id,
                organization_id=org_id,
                page_size=30,
                include_detail=True
            )

        # Handle gRPC response tuple (response, metadata)
        if isinstance(users_result, tuple):
            users_response = users_result[0]
        else:
            users_response = users_result

        # Add users to our list - handle gRPC response
        if hasattr(users_response, 'users'):
            # Convert gRPC repeated field to list and extend
            for user in users_response.users:
                all_users.append(user)

        # Check if there are more pages
        if hasattr(users_response, 'next_page_token') and users_response.next_page_token:
            page_token = users_response.next_page_token
        else:
            break

    # Sync users to local database
    synced_count = 0
    for user in all_users:
        try:
            user_id = user.id

            # Extract email - SCIM spec has emails as an array
            email = ''
            if hasattr(user, 'emails') and user.emails:
                # Get primary email or first email
                emails_list = list(user.emails)
                for email_obj in emails_list:
                    if hasattr(email_obj, 'value'):
                        email = email_obj.value
                        if hasattr(email_obj, 'primary') and email_obj.primary:
                            break  # Use primary email if available
            elif hasattr(user, 'email'):
                email = user.email

            # Extract username
            username = getattr(user, 'userName', getattr(user, 'preferred_username', email if email else user_id))

            # Extract name fields from gRPC object
            # Names in SCIM format: user.name.givenName and user.name.familyName
            first_name = ''
            last_name = ''
            if hasattr(user, 'name') and user.name:
                # SCIM spec uses camelCase for name fields
                first_name = getattr(user.name, 'givenName', getattr(user.name, 'given_name', ''))
                last_name = getattr(user.name, 'familyName', getattr(user.name, 'family_name', ''))

            # Extract groups from gRPC repeated field and convert to simple list
            groups_list = []
            if hasattr(user, 'groups'):
                for group in user.groups:
                    # Groups might be objects with 'value' or 'display' fields
                    if hasattr(group, 'value'):
                        groups_list.append(group.value)
                    elif hasattr(group, 'display'):
                        groups_list.append(group.display)
                    else:
                        groups_list.append(str(group))

            # Transform Scalekit user data to local format
            users_db[user_id] = {
                'id': user_id,
                'email': user.email,
                'username': user.preferred_username if hasattr(user, 'preferred_username') else (email if email else user_id),
                'first_name': first_name,
                'last_name': last_name,
                'active': getattr(user, 'active', True),
                'role': extract_role_from_scalekit_user(user),
                'created_at': datetime.utcnow().isoformat(),
                'updated_at': datetime.utcnow().isoformat(),
                'organization_id': org_id,
                'dp_id': getattr(user, 'dp_id', ''),
                'groups': groups_list,
                'custom_attributes': {}
            }
            synced_count += 1

        except Exception as user_error:
            app.logger.error(f'Error syncing user {getattr(user, "id", "unknown")}: {str(user_error)}')
            continue

    return synced_count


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


@app.route('/')
def index():
    """Home page redirects to users page."""
    return redirect(url_for('users'))


@app.route('/users')
def users():
    """Display all users from the in-memory database."""
    org_id = get_current_org_id()

    # Automatically sync users from Scalekit on page load
    try:
        sync_count = perform_user_sync(org_id)
        if sync_count > 0:
            app.logger.info(f'Auto-synced {sync_count} users on page load')
    except Exception as e:
        # If sync fails, just log the error and show what's in the database
        app.logger.warning(f'Auto-sync failed on page load: {str(e)}')

    # Filter users by organization
    org_users = {
        user_id: user for user_id, user in users_db.items()
        if user.get('organization_id') == org_id
    }

    return render_template('users.html', users=org_users, org_id=org_id)


@app.route('/scim-settings')
def scim_settings():
    """Display SCIM settings page with embedded Scalekit Admin Portal."""
    org_id = get_current_org_id()

    try:
        # Generate portal link for the organization
        portal_link_result = scalekit_client.organization.generate_portal_link(org_id)

        # Handle potential tuple response from gRPC
        if isinstance(portal_link_result, tuple):
            portal_link = portal_link_result[0]
        else:
            portal_link = portal_link_result

        # The portal_link response contains a 'location' property with the embed URL
        embed_url = portal_link.location

        return render_template('scim_settings.html', embed_url=embed_url, org_id=org_id)

    except Exception as e:
        app.logger.error(f'Error generating portal link: {str(e)}')
        return render_template('error.html',
                             error='Failed to load SCIM settings. Please try again later.',
                             details=str(e)), 500


@app.route('/webhooks/scalekit', methods=['POST'])
def handle_webhook():
    """
    Handle incoming webhooks from Scalekit for SCIM events.

    Supported events:
    - organization.directory.user_created
    - organization.directory.user_updated
    - organization.directory.user_deleted
    """
    try:
        # Get the JSON payload
        payload = request.get_json()

        if not payload:
            app.logger.error('Empty webhook payload received')
            return jsonify({'error': 'Empty payload'}), 400

        # Get headers for signature verification
        headers = dict(request.headers)

        # Verify webhook signature using Scalekit SDK
        webhook_secret = os.getenv('SCALEKIT_WEBHOOK_SECRET')
        if webhook_secret:
            try:
                # The SDK's verify_webhook_signature expects payload dict and headers
                is_valid = scalekit_client.verify_webhook_signature(
                    payload=payload,
                    headers=headers,
                    secret=webhook_secret
                )

                if not is_valid:
                    app.logger.warning('Invalid webhook signature')
                    return jsonify({'error': 'Invalid signature'}), 401
            except Exception as verify_error:
                app.logger.error(f'Error verifying webhook signature: {str(verify_error)}')
                # Continue processing if verification method not available
                app.logger.warning('Skipping signature verification due to error')

        event_type = payload.get('type')
        event_data = payload.get('data', {})

        app.logger.info(f'Received webhook event: {event_type}')

        # Handle different event types
        if event_type == 'organization.directory.user_created':
            handle_user_created(event_data)
        elif event_type == 'organization.directory.user_updated':
            handle_user_updated(event_data)
        elif event_type == 'organization.directory.user_deleted':
            handle_user_deleted(event_data)
        else:
            app.logger.warning(f'Unhandled event type: {event_type}')

        # Return 200 to acknowledge receipt
        return jsonify({'status': 'success'}), 200

    except Exception as e:
        app.logger.error(f'Error processing webhook: {str(e)}')
        return jsonify({'error': 'Internal server error'}), 500


def handle_user_created(user_data):
    """
    Handle user_created webhook event.

    Args:
        user_data: User data from the webhook payload
    """
    user_id = user_data.get('id')

    # Debug logging - show what we're receiving
    app.logger.info(f'Processing user_created webhook for user: {user_id}')
    app.logger.debug(f'Full user_data: {user_data}')

    # Extract name fields - in webhook payload, these are at the top level
    # given_name and family_name are direct fields, not nested in a name object
    first_name = user_data.get('given_name', user_data.get('givenName', ''))
    last_name = user_data.get('family_name', user_data.get('familyName', ''))

    # Extract role
    role = extract_role_from_user(user_data)

    # Create user in local database
    users_db[user_id] = {
        'id': user_id,
        'email': user_data.get('email'),
        'username': user_data.get('preferred_username', user_data.get('email')),
        'first_name': first_name,
        'last_name': last_name,
        'active': user_data.get('active', True),
        'role': role,
        'created_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
        'updated_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
        'organization_id': user_data.get('organization_id'),
        'dp_id': user_data.get('dp_id'),
        'groups': user_data.get('groups', []),
        'custom_attributes': user_data.get('custom_attributes', {})
    }

    app.logger.info(f'Created user via webhook: {user_id} ({user_data.get("email")}) with role: {role}')


def handle_user_updated(user_data):
    """
    Handle user_updated webhook event.

    Args:
        user_data: User data from the webhook payload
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
            'role': extract_role_from_user(user_data),
            'updated_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
            'groups': user_data.get('groups', []),
            'custom_attributes': user_data.get('custom_attributes', {})
        })

        app.logger.info(f'Updated user via webhook: {user_id} ({user_data.get("email")})')
    else:
        # User doesn't exist, create it
        app.logger.warning(f'User {user_id} not found for update, creating instead')
        handle_user_created(user_data)


def handle_user_deleted(user_data):
    """
    Handle user_deleted webhook event.

    Args:
        user_data: User data from the webhook payload
    """
    user_id = user_data.get('id')

    if user_id in users_db:
        # Remove user from local database
        deleted_user = users_db.pop(user_id)
        app.logger.info(f'Deleted user via webhook: {user_id} ({deleted_user.get("email")})')
    else:
        app.logger.warning(f'User {user_id} not found for deletion')


def extract_role_from_user(user_data):
    """
    Extract role from user data (from webhook payload).

    Scalekit automatically performs Group-based Role Mapping before sending
    the user data, so we just need to read the roles array directly.

    Args:
        user_data: User data from the webhook

    Returns:
        str: The user's role
    """
    # Get roles array directly - Scalekit does group-to-role mapping for us
    # Roles format: [{"role_name": "billing_admin"}, ...]
    roles = user_data.get('roles', [])

    # Debug logging
    app.logger.info(f'Extracting role from webhook data. Roles array: {roles}')

    if roles and len(roles) > 0:
        # Extract role_name from the first role object
        first_role = roles[0]
        if isinstance(first_role, dict) and 'role_name' in first_role:
            role = first_role['role_name']
            app.logger.info(f'Extracted role: {role}')
            return role
        elif isinstance(first_role, str):
            # Fallback if it's a simple string
            app.logger.info(f'Role is a string: {first_role}')
            return first_role
        else:
            app.logger.warning(f'Unexpected role format: {type(first_role)} - {first_role}')

    # Default role if no roles are present
    app.logger.info('No roles found, defaulting to User')
    return 'User'


@app.route('/api/users')
def api_users():
    """API endpoint to get users as JSON."""
    org_id = get_current_org_id()

    # Filter users by organization
    org_users = {
        user_id: user for user_id, user in users_db.items()
        if user.get('organization_id') == org_id
    }

    return jsonify({
        'users': list(org_users.values()),
        'total': len(org_users)
    })


@app.route('/api/sync-users', methods=['POST'])
def sync_users_from_scalekit():
    """
    API endpoint to manually sync users from Scalekit directory.

    This endpoint is called by the "Sync Users" button and returns
    JSON response with sync status.
    """
    org_id = get_current_org_id()

    try:
        app.logger.info(f'Manual sync triggered for organization: {org_id}')
        synced_count = perform_user_sync(org_id)

        if synced_count == 0:
            return jsonify({
                'status': 'warning',
                'message': 'No directories found for this organization. Please configure SCIM first.',
                'synced_count': 0
            }), 200

        app.logger.info(f'Successfully synced {synced_count} users to local database')

        return jsonify({
            'status': 'success',
            'message': f'Successfully synced {synced_count} users from Scalekit',
            'synced_count': synced_count
        }), 200

    except Exception as e:
        app.logger.error(f'Error syncing users from Scalekit: {str(e)}')
        return jsonify({
            'status': 'error',
            'message': f'Failed to sync users: {str(e)}'
        }), 500


def extract_role_from_scalekit_user(user):
    """
    Extract role from Scalekit user object (from API).

    Scalekit automatically performs Group-based Role Mapping before returning
    the user data, so we just need to read the roles array directly.

    Args:
        user: User object from Scalekit API (gRPC)

    Returns:
        str: The user's role
    """
    # Get roles array directly - Scalekit does group-to-role mapping for us
    # Roles format: [Role(role_name="billing_admin"), ...]
    if hasattr(user, 'roles') and user.roles:
        roles_list = list(user.roles)
        app.logger.info(f'Extracting role from API user. Roles count: {len(roles_list)}')

        if roles_list:
            first_role = roles_list[0]
            app.logger.info(f'First role type: {type(first_role)}, value: {first_role}')

            # Extract role_name from the role object
            if hasattr(first_role, 'role_name'):
                role = first_role.role_name
                app.logger.info(f'Extracted role from role_name field: {role}')
                return role
            elif isinstance(first_role, str):
                # Fallback if it's a simple string
                app.logger.info(f'Role is a string: {first_role}')
                return first_role
            else:
                app.logger.warning(f'Unexpected role format. Attributes: {dir(first_role)}')

    # Default role if no roles are present
    app.logger.info('No roles found in API user, defaulting to User')
    return 'User'


if __name__ == '__main__':
    # Run the Flask app
    debug_mode = os.getenv('FLASK_DEBUG', 'True').lower() == 'true'
    port = int(os.getenv('FLASK_PORT', 5000))

    app.run(debug=debug_mode, port=port, host='0.0.0.0')
