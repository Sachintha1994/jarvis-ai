# Connect your email

The first part connects your main Gmail. [Add more mailboxes](#add-more-mailboxes) covers other Gmail accounts, Outlook, Yahoo and company mail.

Only you can do this part, because it happens in your own Google account. It takes about ten minutes. Google changes its console now and then, so button names may differ slightly. These steps follow Google's pages as read on 2026-12-22.

## Before you start

- Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD`, if you have not yet. See the README.
- Sign in to Google with **the same account whose mailbox Jarvis should read**. In Personal mode, only the account that created the app can use it.
- If your browser is signed in to several Google accounts, check the picture at the top right of the Google page before every step, or use a private window.

## 1. Create a Personal mode app

1. Open https://console.cloud.google.com/auth/overview/personal
2. Create a **new project** when asked. Personal mode is chosen once per project and cannot be changed later, so do not reuse an old project.
3. For the application type, choose **Web application**.
4. Add this authorized redirect URI exactly, with no slash at the end:

   ```
   http://localhost:8000/api/v1/gmail/callback
   ```

5. Accept the terms and choose **Continue**.
6. Copy the **Client ID** and the **Client secret** straight away. The secret cannot be shown again after you close the dialog.

If you are offered only External or Internal, stop and tell Claude. An External app in testing loses access every 7 days.

## 2. Turn on the Gmail API

1. Open https://console.cloud.google.com/apis/library/gmail.googleapis.com
2. Check that the project at the top is the one you just created.
3. Choose **Enable**.

## 3. Give the values to Jarvis

Put them in the `.env` file on your computer. **Do not paste them into a chat or commit them.**

```
GMAIL_ADDRESS=the Gmail address Jarvis should read
GOOGLE_CLIENT_ID=your client ID
GOOGLE_CLIENT_SECRET=your client secret
```

`GMAIL_ADDRESS` is a safety lock. If you sign in to Google with another account by mistake, Jarvis cancels the permission and refuses to connect.

Create the key that encrypts Gmail tokens and mail passwords, and put the printed line in `.env` too:

```
docker compose run --rm --no-deps api python -m app.cli generate-key
```

Keep a copy of that key somewhere safe. Without it the saved connection cannot be read, and you would have to connect again.

## 4. Create your account and connect

1. Start: `docker compose up --build --wait`. The first time it also downloads the free AI model, about 5 GB, so it can take a while.
2. Create your Jarvis login: `docker compose exec api python -m app.cli create-owner --email you@example.com`
3. Open http://localhost:8000 and log in with that email and password.
4. Choose **Connect Gmail**.
5. Google asks for permission to **view your email messages and settings**. With it Jarvis cannot send, change or delete mail.
6. You should see "Gmail is connected".

Use `localhost` in the address, not `127.0.0.1`.

If the start fails:

- **Not enough memory** (the `llm` service stops or keeps restarting): the model needs about 7 GB of free memory inside Docker. To test only the Gmail connection without the model, set `LLM_PROVIDER=sample` and leave `COMPOSE_PROFILES=` empty in `.env`, then start again. Your mail is then listed without priorities and summaries. They fill in after you switch the model on.
- **Port 5432 is already in use**: another PostgreSQL runs on this computer. Set `POSTGRES_PORT=5433` in `.env`.

Your mail of the last 7 days is downloaded now, and the model on your own computer reads it one email at a time. Nothing is sent to an AI company. See the results at http://localhost:8000.

## 5. Tell Claude what happened

Two things still need proof, and only a real account can give it:

- that Google accepts Gmail access for a Personal mode web app
- that the connection still works after 7 days

## Email the briefing

Off until you turn it on, and only for the main Gmail:

1. In Jarvis, open **Settings** and choose **Turn it on at Google** under "Briefing by email".
2. Choose the same Gmail account. Google asks for permission to **send email on your behalf**. Leave the box ticked.
3. The next briefing arrives in your own inbox after 07:00. Settings lists each email and what happened to it.

This permission can only send. Jarvis keeps it apart from the reading permission and uses it only for the briefing to your own address. **Stop sending it** deletes it from Jarvis. It stays in Google's list, because cancelling it there also ends the reading. To remove both, disconnect Gmail.

If Google refuses, open the project from step 1, then **Data access**, and add the scope `https://www.googleapis.com/auth/gmail.send`. This has not been tried with a real account yet.

## Add more mailboxes

In Jarvis, open **Integrations** and choose **Add a mailbox**. Secrets go into that form only, never into a chat. Jarvis reads only the mailboxes you add, and each one gets its own figures on the overview and its own part in the daily briefing.

| Mailbox | What you need | Can Jarvis be limited to reading? |
|---|---|---|
| Another Gmail | Its own free Google project, about ten minutes | Yes, by Google |
| Company mail at Google (Workspace) | A Google project with the audience **Internal**. An administrator may have to allow it. | Yes, by Google |
| Outlook.com, Hotmail, Microsoft 365 | One app registration for all of them | Yes, by Microsoft |
| Yahoo, iCloud, AOL, Zoho, other company mail | An app password and the IMAP server name | No. See below. |

### Another Gmail

A Personal mode app reads only the account that created it, so each Gmail needs its own project. Sign in to Google **with the Gmail you want to add**, repeat steps 1 and 2 above, and paste the client ID and secret into the form instead of `.env`.

### Outlook

Microsoft stopped accepting passwords from mail apps, so Jarvis needs a registration. The form shows the steps. Microsoft may want an Azure account for this, and people report being asked for a payment card. We could not find out for certain whether that is always so. If you do not want to give a card, stop there: nothing else depends on it.

### Yahoo, company and other mail

1. Create an app password in the security settings of the mailbox. For Yahoo see https://help.yahoo.com/kb/SLN15241.html. A company may use the normal mail password; ask the IT department for that and for the IMAP server.
2. Fill in the form. Jarvis fills in the server for well-known providers. It tries the connection before it saves anything.

Unlike the Google and Microsoft permissions, such a password is not limited to reading. Jarvis stores it encrypted and opens the mailbox read-only, so it does not even mark mail as read. You can delete an app password at the provider at any time. Only encrypted connections with a valid certificate are accepted.

For Outlook and these mailboxes, Jarvis reads the inbox and the sent folder only.

### Tested so far

The IMAP part was tested with a real mail server program (Dovecot), and Gmail and Outlook with imitations. None of them has been tested with a real second account yet.

## Disconnect

Choose **Disconnect** beside the mailbox in **Integrations**, or for all mailboxes at once:

```
docker compose exec api python -m app.cli disconnect-mail
```

This deletes the saved tokens and passwords, and cancels the permission at Google. Permissions at Microsoft and app passwords have to be removed at the provider. Mail already downloaded stays. Google's own list is at https://myaccount.google.com/permissions
