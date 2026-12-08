# Optional Pixeldrain uploader

Set PIXELDRAIN_API_KEY in your local environment. Never commit credentials.

Run `python -m nion.pixeldrain FILE --authorized` only for files you have permission to distribute. Uploads are streamed over HTTPS and checked against the returned size and SHA-256. History is stored in Documents/NION/uploads.jsonl. No automatic retries or deletion. A failed or interrupted request may have created a remote file; check your account before retrying. This module does not modify translation or APK builds.
