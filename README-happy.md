# Optional review-processing integration

This component can reuse a user-authorized session for the target service and submit a configured review. It is optional and is invoked by the central automation workflow when enabled.

## Security

- The repository is public; do not store account names, passwords, session cookies, access tokens, refresh tokens, or browser storage exports in tracked files.
- Supply credentials and encrypted session material only through private GitHub Actions Secrets.
- Never paste session material into chat, Issues, pull requests, workflow inputs, or logs.
- Treat workflow artifacts and caches as sensitive even when the session payload is encrypted. Keep retention short and scope access to maintainers.
- The helper is limited to the target service's session data. Do not export unrelated browser cookies or Google account storage.
- If a session is expired or revoked, register a fresh user-authorized session through the supported setup process. Do not bypass authentication checks or CAPTCHA.

## Operation

The central workflow controls when this integration runs. The implementation avoids resubmitting a review when the previous submission result is uncertain, to reduce duplicate actions.

Configure the required secret values in the repository's **Settings → Secrets and variables → Actions** page. Secret names and values should be managed by maintainers; values must never be committed to this repository.

## Verification

Use the read-only check mode to validate a session without submitting a review. Test posting and reward confirmation only against the account owner's explicit authorization. Inspect logs and reports to ensure they contain no credentials, cookies, raw browser state, or unrelated personal information.
