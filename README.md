# Scalekit SCIM Integration Example

A demonstration Python web application showing how to integrate [Scalekit](https://scalekit.com)'s SCIM functionality into a B2B application. This example implements directory synchronization, webhook handling, and the embedded admin portal for SCIM configuration.

## Features

This sample application demonstrates:

1. **Users Directory Page** - Displays users from an in-memory database with information like email, role, and status
2. **Manual User Sync** - One-click button to fetch and sync all users from Scalekit's directory API
3. **SCIM Settings Page** - Embeds Scalekit's Admin Portal for easy SCIM configuration by organization admins
4. **Webhook Integration** - Listens for SCIM events from Scalekit and automatically syncs the local user database

## Prerequisites

- Python 3.8 or higher (Python 3.9+ recommended)
- A Scalekit account ([sign up here](https://scalekit.com))
- Basic understanding of SCIM and webhooks

## Installation

1. **Clone or download this repository**

```bash
git clone <repository-url>
cd python-scim-example
```


2**Install dependencies**

```bash
pip install -r requirements.txt
```

4. **Configure environment variables**

Copy the `.env.example` file to `.env`:

```bash
cp .env.example .env
```

Edit the `.env` file with your Scalekit credentials:


```env
SCALEKIT_ENVIRONMENT_URL=https://your-env.scalekit.com
SCALEKIT_CLIENT_ID=your_client_id_here
SCALEKIT_CLIENT_SECRET=your_client_secret_here
SCALEKIT_WEBHOOK_SECRET=your_webhook_secret_here
DEFAULT_ORG_ID=org_12345
```

To get these credentials:
- Log in to your [Scalekit Dashboard](https://app.scalekit.com)
- Navigate to **Settings** to find your Client ID and Client Secret
- Navigate to **Webhooks** to create a webhook endpoint and get your webhook secret
- Check [Quick start]('https://docs.scalekit.com/directory/scim/quickstart') for setting up webhooks
- create an org in scalkit dashboard and get the org id for which the scim needs to be configured
  use that org id as DEFAULT_ORG_ID in the .env file

## Running the Application

Start the Flask development server:

```bash
python app.py
```

The application will be available at `http://localhost:5000`


## Usage Guide

### 1. View Users

Navigate to `http://localhost:5000/users` to see the users directory. Initially, you'll see two sample users. As you configure SCIM and sync users from your identity provider, they'll appear here automatically.


### 2. Configure SCIM

1. Navigate to `http://localhost:5000/scim-settings`
2. The embedded Scalekit Admin Portal will load
3. Select your identity provider (Okta, Azure AD, Google Workspace, etc.)
4. Copy the SCIM endpoint URL and Bearer token provided
5. Configure these credentials in your identity provider's SCIM settings
6. Enable user provisioning

### 3. Test Webhook Integration

To receive webhooks, your application needs to be accessible from the internet. For local development, you can use tools like [ngrok](https://ngrok.com):

```bash
ngrok http 5000
```

Then configure the webhook URL in your Scalekit Dashboard:
- Webhook URL: `https://your-ngrok-url.ngrok.io/webhooks/scalekit`
- Select events: `organization.directory.user_created`, `organization.directory.user_updated`, `organization.directory.user_deleted`

### 4. Sync Users

Once SCIM is configured:
1. Create a new user in your identity provider
2. The webhook will be triggered automatically
3. The user will appear in the Users page
4. Updates and deletions will also sync in real-time

## Webhook Events

The application handles three SCIM webhook events:

| Event Type | Description | Action |
|------------|-------------|--------|
| `organization.directory.user_created` | New user provisioned via SCIM | Creates user in local database |
| `organization.directory.user_updated` | User information updated | Updates existing user record |
| `organization.directory.user_deleted` | User deprovisioned | Removes user from local database |

## Security Considerations

### Webhook Signature Verification

The application verifies webhook signatures using HMAC SHA256 to ensure requests are from Scalekit:

```python
def verify_webhook_signature(payload, signature, secret):
    expected_signature = hmac.new(
        secret.encode('utf-8'),
        payload,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected_signature, signature)
```

## Customization

### Changing Role Mapping

The `extract_role_from_user()` function in `app.py` determines how roles are assigned to users. Customize this based on your business logic:

```python
def extract_role_from_user(user_data):
    # Your custom role mapping logic here
    groups = user_data.get('groups', [])
    for group in groups:
        if 'admin' in group.lower():
            return 'Admin'
    return 'User'
```


## Resources

- [Scalekit Documentation](https://docs.scalekit.com)
- [SCIM Quickstart Guide](https://docs.scalekit.com/directory/scim/quickstart/)
- [Admin Portal Guide](https://docs.scalekit.com/directory/guides/admin-portal/)
- [Webhook Events Reference](https://docs.scalekit.com/reference/webhooks/directory-events/)
- [Python SDK Repository](https://github.com/scalekit-inc/scalekit-sdk-python)

## Troubleshooting

### Portal Link Expires Quickly

The generated portal link expires after 1 minute for security. The SCIM Settings page automatically refreshes to generate a new link if you're inactive for too long.

### Webhooks Not Being Received

1. Ensure your webhook endpoint is publicly accessible
2. Verify the webhook URL is correctly configured in Scalekit Dashboard
3. Check that the webhook secret in `.env` matches your Scalekit Dashboard
4. Review application logs for signature verification errors

### Users Not Syncing

1. Verify SCIM is properly configured in your identity provider
2. Check that the correct events are enabled in Scalekit Dashboard
3. Test the webhook endpoint manually using tools like Postman
4. Review the application logs for any errors during webhook processing

## Support

For issues or questions:

- [Scalekit Documentation](https://docs.scalekit.com)
- [Scalekit Support](https://scalekit.com/support)
- [GitHub Issues](https://github.com/scalekit-inc/scalekit-sdk-python/issues)
