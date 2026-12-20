# Security policy

## Reporting a vulnerability

Please **do not** open a public issue for a security problem. Use your hosting platform's private vulnerability reporting
(on GitHub: the repository's **Security** tab, **Report a vulnerability**), or contact the maintainer privately.
Include what you found, how to reproduce it, and the version.

## Things this project is careful about

- API keys (for example `GEMINI_API_KEY`) are read from environment variables only and are never stored or logged.
- Screenshots and clip frames are blurred locally first; the studio only ever sends the blurred copies, and only after you
  look at them and tick an approval box. (Plain frames taken from a clip are deleted right after blurring.)
- **Limits of the blur.** It is automatic text detection (OCR) on your computer. It hides emails, phone numbers, long
  digit strings and any words you list. It does **not** hide faces, logos, photos or text the OCR misses, so you must look at
  every blurred picture and not approve if anything private is visible. Do not use Gemini on private material.
- The dashboard listens on `127.0.0.1` (this computer only). Do not expose it to a network without adding your own
  authentication.

## If you committed a key by mistake

Deleting the file is not enough, because it stays in the git history. Revoke the key at its provider and create a new one.
