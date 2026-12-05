# Acceptable use (Dataviv staff and contractors)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<People / HR>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

Everyone at Dataviv (staff, contractors, interns) reads this and signs it when they join and every 12 months
(HR Policies in Dataviv's HRMS records the sign-off).

## Devices

- Work on a Dataviv laptop enrolled in MDM: disk encryption on, screen lock within 5 minutes, automatic updates,
  antivirus / EDR, firewall. `<If personal laptops are allowed: the same settings, enrolled, and wiped of work data
  when you leave.>`
- Phones with work e-mail or MFA apps: screen lock, encryption, up-to-date OS.
- Don't let others use your work laptop. Lock it when you step away, even at home.
- Report a lost or stolen device at once so it can be wiped and your keys revoked.

## Accounts and secrets

- Use your own accounts with MFA. Keep passwords in the password manager.
- Never put secrets in code, tickets, chat or e-mail. If you commit one by mistake, tell the engineering lead at
  once: it will be rotated.
- Don't approve an MFA prompt you didn't start.

## Code and customer data

- Customer production data never goes on your laptop, test sites or shared drives, except support data handled
  under `11_DATA_RETENTION_AND_DELETION.md`.
- Access a customer system only with that customer's approval for the ticket (`03_ACCESS_CONTROL_POLICY.md` §4).
- Don't copy Dataviv source code to personal accounts or repositories.

## AI tools

- Use only approved AI tools (`<list>`) under business terms that don't train on our input.
- Never paste customer data, personal data, secrets or keys into an AI tool.
- Review AI-written code as your own: you are responsible for it.

## Working remotely

- Use a private, password-protected network; on public Wi-Fi use `<the VPN>` or a phone hotspot.
- Keep screens out of view of others in public places; no customer calls in public spaces.
- Paper with customer or staff data is not kept at home; shred anything printed.

## Don't

- Test the security of anyone's systems (customers, suppliers, the internet) without written permission. Scans
  run only against Dataviv's own test stacks.
- Install pirated or unknown software, or browser extensions with access to all sites, without approval.
- Use work accounts for personal business, or personal accounts for work data.

## What is recorded

Dataviv records sign-ins and admin actions on its systems (git host, cloud, servers, e-mail, its HRMS) and device
compliance from MDM, to protect customers and investigate incidents. Personal content on devices is not inspected
except during a security investigation, as the law allows.

Breaking these rules can lead to access being removed and to `<the disciplinary process / contract termination>`.
