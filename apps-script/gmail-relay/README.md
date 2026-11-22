# Gmail relay (Google Apps Script)

This relay replaces the GitHub Actions Gmail OAuth refresh-token flow without changing the existing Google Cloud project or its OAuth clients. The old Gmail API sender remains as an automatic fallback until both relay secrets are configured.

## 1. Create a standalone Apps Script project

1. Sign in to the Gmail account that should send the report and open https://script.google.com/home/projects/create
2. Replace the editor contents with `apps-script/gmail-relay/Code.gs` from this repository.
3. In **Project Settings → Script Properties**, add:
   - Property: `RELAY_TOKEN`
   - Value: a newly generated random secret (at least 32 random bytes; do not reuse a password).
4. Save the project.

Do not paste the token into this repository, a source file, an issue, or a chat.

## 2. Deploy the web app

1. Select **Deploy → New deployment → Web app**.
2. Description: `GitHub daily report relay`.
3. Execute as: **Me** (the account that owns the script).
4. Who has access: **Anyone** (including anonymous access), if this option is offered.
5. Deploy and complete the one-time Google authorization prompt as the sending Gmail account.
6. Copy the deployed Web app URL ending in `/exec`.

The endpoint is intentionally anonymous at the Google access layer so a GitHub-hosted runner can call it without a Google login. The script independently checks the secret token before sending. If the anonymous access option is unavailable for this account, stop here; do not choose a weaker alternative or expose the endpoint without the token check.

## 3. Add GitHub Actions secrets

In the repository **Settings → Secrets and variables → Actions → New repository secret**, add:

- `GMAIL_RELAY_URL`: the deployed `/exec` URL.
- `GMAIL_RELAY_TOKEN`: exactly the same random secret stored as the Apps Script `RELAY_TOKEN` property.

Keep the existing `GMAIL_TO` secret. Do not delete the old `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, or `GMAIL_REFRESH_TOKEN` yet; they are the fallback until the relay is tested.

## 4. Test before switching

Run the repository workflow manually using its normal notification test path only after the relay is deployed and both secrets are present. Confirm one report arrives with the same HTML layout and inline PNG. The workflow automatically uses the existing Gmail API sender whenever either relay secret is missing; it switches to Apps Script only when both are present.

After a successful relay test and a subsequent scheduled report, the old OAuth secrets can be considered for removal separately. Do not remove them before that verification.

## Security and limits

- The web app URL is not a credential. The random relay token is.
- Anyone who obtains both URL and token could send mail through the owner's account; keep the token private and rotate it immediately if exposed.
- This relay accepts report content only and rejects missing/incorrect tokens.
- Consumer Gmail Apps Script quota is currently 100 email recipients per day; this one-recipient daily report is far below it. Google can change quotas.
- Apps Script ContentService responses may redirect to a Google-hosted URL; the Python client follows redirects and verifies the JSON `ok` response.
