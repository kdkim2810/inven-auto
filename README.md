# Inven automation

Python-based automation and reporting workflows for Inven, optional review processing, and backup-status aggregation.

## Security model

- This repository is public. Treat every tracked file, workflow definition, test fixture, commit, and Actions log as publicly readable.
- Account credentials, OAuth tokens, refresh tokens, session state, webhook URLs, service-account JSON, and recipient addresses must be stored only in GitHub Actions Secrets or an equivalent private secret manager.
- Never add real account identifiers, personal progress snapshots, cloud resource identifiers, or operational scheduler IDs to source files or test fixtures.
- Workflow files may refer to secret *names* using GitHub expressions; they must never contain secret values.
- Use narrowly scoped, read-only repository access tokens where possible. Do not print credentials or account identifiers in Actions logs.
- Public workflow runs and artifacts may be visible to everyone. Upload only sanitized, non-personal test output.

## Components

- Inven sign-in, attendance, reward processing, and experience reporting.
- Optional review-processing integration using a separately supplied encrypted session.
- Aggregated status reporting and email delivery through configured private credentials.
- Optional backup and filter-status integrations loaded from separately maintained repositories.

## Configuration

Configure required values in **Settings → Secrets and variables → Actions**. Do not put credentials in Issues, pull requests, source files, test fixtures, or chat messages.

The workflow definitions document which secret names are consumed. Secret values are never required in the repository.

## Local checks

```bash
python -m unittest discover -s tests -v
```

Use Python 3.12 and install dependencies from `requirements.txt`. Browser-dependent checks may additionally require Playwright Chromium.

## Maintainer checklist

1. Review every changed file and generated artifact before merging.
2. Check that test data is synthetic and contains no account-specific values.
3. Confirm workflow permissions are minimal and forked pull requests cannot access secrets.
4. Inspect Actions logs and artifacts for accidental personal data before making a workflow public.
5. If a credential was ever committed, revoke and rotate it; deleting the current copy does not remove it from Git history.
