# Deployment

Nothing here has been done yet. Each step on a real server needs the owner's approval first. The scripts were tried on a local copy, see [implementation-status.md](implementation-status.md).

## What you need

- A Linux server with Docker and Compose 2.24 or newer. The target is one Oracle Cloud Always Free Ampere server with 2 processors and 12 GB of memory. Choose only what Oracle marks "Always Free" and do not upgrade the account, so that nothing can be charged.
- A domain name that points to the server
- About 25 GB of free disk space

Open ports 80 and 443 to everyone, and 22 only to your own address, both in Oracle's network rules and in the server's firewall. The database and the API have no open port.

## First start

1. Copy the project to the server, then:

   ```
   cp infrastructure/server.env.example .env
   chmod 600 .env
   ```

2. Fill in `.env`. Keep a copy of `BACKUP_PASSPHRASE` and `TOKEN_ENCRYPTION_KEYS` somewhere else: without them a backup is of no use.
3. In the Google project, add `https://<domain>/api/v1/gmail/callback` as a second redirect URI.
4. Get the certificate. Let's Encrypt may write to the address you give when something is wrong.

   ```
   infrastructure/scripts/first-certificate.sh you@example.com
   ```

5. Start:

   ```
   infrastructure/scripts/deploy.sh
   ```

6. Create the account, unless you restore a backup with one in it:

   ```
   docker compose exec api python -m app.cli create-owner --email you@example.com
   ```

7. Open `https://<domain>` and log in.

### Bring the data from your computer

On your computer, set `COMPOSE_PROFILES=local-llm,backup` and `BACKUP_PASSPHRASE` in `.env` and start Jarvis. The backup is in the folder `backups`. On the server, use the same `BACKUP_PASSPHRASE` and `TOKEN_ENCRYPTION_KEYS`, copy the file into `backups`, and restore it as below. Then switch Jarvis off on your computer, or both will read the mail and send the briefing.

## Update and go back

`infrastructure/scripts/deploy.sh` makes a backup, keeps the running version, builds the new one and waits until every part is healthy.

If the new version is bad, `infrastructure/scripts/rollback.sh` shows what it would go back to, and `rollback.sh --yes` does it. Mail that arrived since is fetched again. Tasks and notes added since are only in the database that it keeps under another name.

## Backups

The `backup` service makes one a day, encrypted, in the folder `backups`, and keeps 14.

```
docker compose exec backup bash /backup.sh now
docker compose exec backup bash /backup.sh check <file>
```

To restore:

```
docker compose stop api worker operations
docker compose exec backup bash /backup.sh restore <file>
docker compose up --detach --wait
```

On your own computer leave out `operations`. The database of before stays as `jarvis_before_<time>`. When all is well, delete it with `docker compose exec backup dropdb <name>`.

A backup on the same disk does not survive the loss of the server. Set `BACKUP_UPLOAD_URL` so that each one is also copied away. With Oracle: make a private bucket, then a pre-authenticated request for the bucket that allows writing objects only, and use its address. Such a request has an end date, and `backup_not_copied` appears after it. Oracle's free storage is 20 GB. Nothing deletes old copies there, so add a lifecycle rule in the bucket.

Try a restore every few months.

## Monitoring

`operations` checks every five minutes. The names of the problems are in its log and in the message to the outside service.

| Name | Meaning |
|---|---|
| `api_not_ready` | The API or the database does not answer |
| `worker_stands_still` | A mailbox has waited more than an hour for its sync |
| `certificate_bad` | The certificate is wrong or ends within 14 days |
| `backup_old` | The newest backup is older than 26 hours |
| `backup_not_copied` | The copy was refused |
| `disk_almost_full` | Less than 2 GB free |

For an email when something is wrong, make a free check at healthchecks.io with a period of 5 minutes, and put its address in `MONITOR_PING_URL`. It also writes when the server is gone. It only gets the names above.

Logs: `docker compose logs -f api worker web operations`. Each container keeps at most 50 MB.
