# Known issues

## Needs the owner

| Issue | What to do |
|---|---|
| Google may end the Gmail connection after 7 days, if the app is not in Personal mode as expected | Jarvis then shows "Sign in again" under Integrations. If it happens around 2026-12-29, the Google project has to be changed. |
| No real briefing email has been sent. Whether a Personal mode app may use `gmail.send` is not proven. | Turn it on in Settings, and see if the email arrives the next morning |
| Outlook, Yahoo, company mail and a second Gmail were never tried with a real account | Add one under Integrations |
| The free model needs about a minute for each email on the owner's laptop (60 to 135 seconds, measured before the last change) | Give Docker more processor threads, see the README. The new speed is not measured. |

## Before Jarvis goes on the internet

| Issue | |
|---|---|
| **No second login factor.** A stolen password would open all mail. | To be built before the first public start |
| Never built or run on ARM, which the free Oracle server uses | Every package and image is offered for ARM. Build there first. |
| Let's Encrypt, healthchecks.io and Oracle's storage were not tried | They need a domain and accounts |
| Oracle may take back a free server that stays under 20% use for 7 days | The local model's memory should keep it above that. Backups are copied elsewhere. |
| Mail text is not encrypted in the database itself | Oracle encrypts its disks. Mail tokens and backups are encrypted. |

## Limits

- The model can be wrong. In tests it missed a deadline written in romanized Sinhala. It answers romanized Sinhala in Sinhala letters or English.
- Reply drafts from the local model are plain and short. Without the owner's words they have gaps to fill in. Mail in romanized Sinhala gets a draft in English, often a weak one.
- Notifications need Jarvis open in a browser tab. The browser may delay them when the tab has been in the background for long.
- A reply draft is based on one email, not on the whole conversation. Changes made in its box are not saved.
- A sender rule is for one address. Someone who writes from several needs several rules.
- Attachments are not opened. Jarvis does not know what is in them.
- Spam folders are not read. For Outlook and IMAP only the inbox and the sent folder are.
- An IMAP password is not limited to reading, because IMAP has no such thing. Jarvis itself only reads.
- After a crash in the middle of sending, that day's briefing is not emailed again. It is still in Jarvis.
- Reminders are shown in Jarvis, not sent.
- Turning off the briefing email deletes the send permission here. Google keeps it in the owner's list until the owner removes it there, because cancelling it would also end reading.
- Login limits are counted in memory, so they start again with the API.

## Development

- The GitHub Actions file has never run, because there is no repository on GitHub yet.
- There are no automated browser tests.
- On Windows the backend outside Docker needs WSL, because of the PostgreSQL driver.
