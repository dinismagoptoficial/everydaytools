# Security

This is a private install. Job endpoints require a session and check the owner on every read, upload, run, download, cancel and delete. An administrator can see status. The interface does not let an administrator download another person's documents.

Passwords use Argon2id. Session and recovery tokens are random and stored only as hashes. Changing a password revokes other sessions. Disabled accounts lose access immediately.

Uploads go to a random directory per job. The API checks the real format, rejects unsupported extensions, and never uses the uploaded name as a path. SMTP and IMAP passwords are encrypted with AES-GCM. The key comes from `EVERYDAY_SECRET_KEY` or `/data/database/secret.key`. API tokens and phone links are stored as hashes. A phone link is bound to the browser session that created it, works for one job, closes after the phone finishes sending, and expires after 15 minutes.

Converters run in child processes with time, file and memory limits. The worker has no network. Landlock confines each converter to its job directory when the kernel provides it. If Landlock is missing, conversion still runs with those other limits, and the health check says so.

Archive extraction rejects absolute paths, `..` and links. There are limits on file count, expanded size, time and quota.

Limits: isolation reduces damage. It does not prove the converters are safe. Keep the kernel, Docker and dependencies updated. The upload check identifies the format. It is not an antivirus.
