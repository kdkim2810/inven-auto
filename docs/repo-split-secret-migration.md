# Centralized credential management

Feature repositories should contain source code and tests only. Runtime credentials belong in the central repository's private **Settings → Secrets and variables → Actions** configuration.

## Repository access

Use a fine-grained access token restricted to only the required repositories and the minimum permissions needed to read their contents. Prefer short-lived credentials where supported. Do not commit the token or paste it into workflow files, Issues, pull requests, or logs.

## Service credentials

Store service credentials, OAuth client secrets, refresh tokens, webhook URLs, service-account JSON, recipient addresses, and encrypted session payloads as GitHub Actions Secrets. Store non-sensitive feature switches as Actions Variables.

Do not print service-account email addresses or other account identifiers in public workflow logs. Validate credentials in memory and emit only generic success/failure messages.

## Migration safeguards

- Do not delete or rotate existing credentials until the replacement path has been tested.
- Verify each dependent workflow after moving a secret.
- If a credential was ever committed to Git history, revoke and rotate it. Removing it from the latest commit is not sufficient.
- Keep test fixtures synthetic and remove real run IDs, personal account snapshots, and cloud resource identifiers.
