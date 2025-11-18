"""
Scalekit SCIM Integration Example Application

This Flask application demonstrates how to integrate Scalekit's SCIM functionality
into a B2B application. It includes:
1. A users page displaying users from an in-memory database
2. A SCIM settings page with embedded Scalekit Admin Portal
3. Webhook endpoint to receive and process SCIM events
"""
import json
import os
import hmac
import hashlib
import time
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from scalekit import ScalekitClient
from dotenv import load_dotenv

# Import handlers
from handlers import (
    handle_user_created,
    handle_user_updated,
    handle_user_deleted,
)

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
users_db = {
}

# Track last webhook update time for UI refresh
last_webhook_update = {
    'timestamp': 0
}

# Helper function to get current user's org_id
# In a real application, this would come from the authenticated session
def get_current_org_id():
    """Get the organization ID for the current logged-in user."""
    # For demonstration purposes, using a default org_id
    # In production, this would come from the authenticated user's session
    return session.get('org_id', os.getenv('DEFAULT_ORG_ID', 'org_12345'))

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
    try:
        # Get the JSON payload
        payload = request.get_json()



        app.logger.warning("Payload received: ", payload)

        if not payload:
            app.logger.error('Empty webhook payload received')
            return jsonify({'error': 'Empty payload'}), 400

        # Get headers for signature verification

        app.logger.warning("Headers received: ", request.headers)

        # Verify webhook signature
        webhook_secret = os.getenv('SCALEKIT_WEBHOOK_SECRET')
        if webhook_secret:
            try:
                # First, try using Scalekit SDK's verification method
                is_valid = scalekit_client.verify_webhook_payload(
                    payload=request.get_data(), # Raw data for signature verification
                    headers=request.headers,
                    secret=webhook_secret
                )

                if not is_valid:
                    app.logger.warning('Invalid webhook signature (SDK verification)')
                    return jsonify({'error': 'Invalid signature'}), 401
            except Exception as verify_error:
                app.logger.warning(f'SDK verification failed: {str(verify_error)}')
                return jsonify({'error': 'Invalid signature'}), 401
        else:
            app.logger.warning('SCALEKIT_WEBHOOK_SECRET not configured, skipping signature verification')

        event_type = payload.get('type')
        event_data = payload.get('data', {})

        app.logger.info(f'Received webhook event: {event_type}')

        # Handle different event types
        if event_type == 'organization.directory.user_created':
            handle_user_created(event_data, users_db)
        elif event_type == 'organization.directory.user_updated':
            handle_user_updated(event_data, users_db)
        elif event_type == 'organization.directory.user_deleted':
            handle_user_deleted(event_data, users_db)
        else:
            app.logger.warning(f'Unhandled event type: {event_type}')

        # Update timestamp to trigger UI refresh
        last_webhook_update['timestamp'] = time.time()

        # Return 200 to acknowledge receipt
        return jsonify({'status': 'success'}), 200

    except Exception as e:
        app.logger.error(f'Error processing webhook: {str(e)}')
        return jsonify({'error': 'Internal server error'}), 500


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


@app.route('/api/webhook-status')
def webhook_status():
    """API endpoint to check if there's been a webhook update."""
    return jsonify({
        'last_update': last_webhook_update['timestamp']
    })


if __name__ == '__main__':
    # Run the Flask app
    debug_mode = os.getenv('FLASK_DEBUG', 'True').lower() == 'true'
    port = int(os.getenv('FLASK_PORT', 5000))

    app.run(debug=debug_mode, port=port, host='0.0.0.0')
