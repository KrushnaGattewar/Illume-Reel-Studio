# Security policy

## Reporting a vulnerability

Please **do not** open a public issue for a security problem. Use your hosting platform's private vulnerability reporting
(on GitHub: the repository's **Security** tab, **Report a vulnerability**), or contact the maintainer privately.
Include what you found, how to reproduce it, and the version.

## Things this project is careful about

- API keys (for example `GEMINI_API_KEY`) are read from environment variables only and are never stored or logged.
- Screenshots are blurred locally first; only blurred, user-approved images can be sent to an outside service.
- The dashboard listens on `127.0.0.1` (this computer only). Do not expose it to a network without adding your own
  authentication.

## If you committed a key by mistake

Deleting the file is not enough, because it stays in the git history. Revoke the key at its provider and create a new one.
