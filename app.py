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
    # Get the raw payload for signature verification
    payload = request.get_data()

    # Get the signature from headers
    # Scalekit typically sends signature in a specific header
    signature = request.headers.get('X-Scalekit-Signature', '')

    # Verify webhook signature
    webhook_secret = os.getenv('SCALEKIT_WEBHOOK_SECRET')
    if webhook_secret and not verify_webhook_signature(payload, signature, webhook_secret):
        app.logger.warning('Invalid webhook signature')
        return jsonify({'error': 'Invalid signature'}), 401

    # Parse the webhook payload
    try:
        event = request.get_json()
    except Exception as e:
        app.logger.error(f'Error parsing webhook payload: {str(e)}')
        return jsonify({'error': 'Invalid payload'}), 400

    event_type = event.get('type')
    event_data = event.get('data', {})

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


def handle_user_created(user_data):
    """
    Handle user_created webhook event.

    Args:
        user_data: User data from the webhook payload
    """
    user_id = user_data.get('id')

    # Extract name fields - try both snake_case and camelCase for compatibility
    name_obj = user_data.get('name', {})
    first_name = name_obj.get('given_name', name_obj.get('givenName', ''))
    last_name = name_obj.get('family_name', name_obj.get('familyName', ''))

    # Create user in local database
    users_db[user_id] = {
        'id': user_id,
        'email': user_data.get('email'),
        'username': user_data.get('preferred_username', user_data.get('email')),
        'first_name': first_name,
        'last_name': last_name,
        'active': user_data.get('active', True),
        'role': extract_role_from_user(user_data),
        'created_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
        'updated_at': user_data.get('occurred_at', datetime.utcnow().isoformat()),
        'organization_id': user_data.get('organization_id'),
        'dp_id': user_data.get('dp_id'),
        'groups': user_data.get('groups', []),
        'custom_attributes': user_data.get('custom_attributes', {})
    }

    app.logger.info(f'Created user via webhook: {user_id} ({user_data.get("email")})')


def handle_user_updated(user_data):
    """
    Handle user_updated webhook event.

    Args:
        user_data: User data from the webhook payload
    """
    user_id = user_data.get('id')

    # Extract name fields - try both snake_case and camelCase for compatibility
    name_obj = user_data.get('name', {})
    first_name = name_obj.get('given_name', name_obj.get('givenName', ''))
    last_name = name_obj.get('family_name', name_obj.get('familyName', ''))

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
    Extract role from user data.

    This is a helper function to determine the user's role from their groups
    or custom attributes. Customize this based on your role mapping logic.

    Args:
        user_data: User data from the webhook

    Returns:
        str: The user's role
    """
    # Check if there's a role in custom attributes
    custom_attrs = user_data.get('custom_attributes', {})
    if 'role' in custom_attrs:
        return custom_attrs['role']

    # Check roles array
    roles = user_data.get('roles', [])
    if roles and len(roles) > 0:
        return roles[0]

    # Check groups and map to roles
    groups = user_data.get('groups', [])
    for group in groups:
        group_name = group.lower() if isinstance(group, str) else ''
        if 'admin' in group_name:
            return 'Admin'
        elif 'manager' in group_name:
            return 'Manager'

    # Default role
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
    Sync users from Scalekit directory to local database.

    This endpoint fetches all users from the organization's directory
    via Scalekit API and updates the local database.
    """
    org_id = get_current_org_id()

    try:
        # First, get the directories for this organization
        app.logger.info(f'Fetching directories for organization: {org_id}')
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
            return jsonify({
                'status': 'warning',
                'message': 'No directories found for this organization. Please configure SCIM first.',
                'synced_count': 0
            }), 200

        # Get the first directory (most organizations have one directory)
        directory = directories_list[0]
        directory_id = directory.id

        app.logger.info(f'Syncing users from directory: {directory_id}')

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
            # The attribute is 'users', not 'directory_users'
            if hasattr(users_response, 'users'):
                # Convert gRPC repeated field to list and extend
                for user in users_response.users:
                    all_users.append(user)

            # Check if there are more pages
            if hasattr(users_response, 'next_page_token') and users_response.next_page_token:
                page_token = users_response.next_page_token
            else:
                break

        app.logger.info(f'Total fetched {len(all_users)} users from Scalekit')

        # Sync users to local database
        synced_count = 0
        for user in all_users:
            try:
                user_id = user.id

                # Extract name fields from gRPC object
                first_name = ''
                last_name = ''
                if hasattr(user, 'name') and user.name:
                    first_name = getattr(user.name, 'given_name', '')
                    last_name = getattr(user.name, 'family_name', '')

                # Extract groups from gRPC repeated field
                groups_list = []
                if hasattr(user, 'groups'):
                    groups_list = list(user.groups)

                # Transform Scalekit user data to local format
                users_db[user_id] = {
                    'id': user_id,
                    'email': user.email if hasattr(user, 'email') else '',
                    'username': getattr(user, 'preferred_username', user.email if hasattr(user, 'email') else user_id),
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

        app.logger.info(f'Successfully synced {synced_count} users to local database')

        return jsonify({
            'status': 'success',
            'message': f'Successfully synced {synced_count} users from Scalekit',
            'synced_count': synced_count,
            'directory_id': directory_id
        }), 200

    except Exception as e:
        app.logger.error(f'Error syncing users from Scalekit: {str(e)}')
        return jsonify({
            'status': 'error',
            'message': f'Failed to sync users: {str(e)}'
        }), 500


def extract_role_from_scalekit_user(user):
    """
    Extract role from Scalekit user object.

    Args:
        user: User object from Scalekit API

    Returns:
        str: The user's role
    """
    # Check custom attributes
    if hasattr(user, 'custom_attributes') and user.custom_attributes:
        custom_attrs = user.custom_attributes
        if hasattr(custom_attrs, 'role'):
            return custom_attrs.role
        elif isinstance(custom_attrs, dict) and 'role' in custom_attrs:
            return custom_attrs['role']

    # Check roles array
    if hasattr(user, 'roles') and user.roles:
        return user.roles[0] if isinstance(user.roles, list) else str(user.roles)

    # Check groups
    if hasattr(user, 'groups') and user.groups:
        for group in user.groups:
            group_name = str(group).lower()
            if 'admin' in group_name:
                return 'Admin'
            elif 'manager' in group_name:
                return 'Manager'

    # Default role
    return 'User'


if __name__ == '__main__':
    # Run the Flask app
    debug_mode = os.getenv('FLASK_DEBUG', 'True').lower() == 'true'
    port = int(os.getenv('FLASK_PORT', 5000))

    app.run(debug=debug_mode, port=port, host='0.0.0.0')
