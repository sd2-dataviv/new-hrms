# Information security policy (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Director: name, role, signature>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

## 1. Purpose

Customers trust Dataviv with software that holds their employees' pay, ID and attendance data, and sometimes with
access to their systems. Dataviv keeps its code, releases, hosted environments and the customer data it touches
confidential, correct and available. This policy sets the rules for the scope in `01_ISMS_SCOPE.md`; documents
03–12 give the detail.

## 2. Objectives (measured every quarter)

| # | Objective | Measure |
|---|---|---|
| 1 | No security release ships with a known critical or high finding left open without a written reason | scan reports per release (`docs/compliance/scans/<date>/`), corrective actions register |
| 2 | Every change to `master` goes through a pull request reviewed by someone other than the author | git host branch protection settings, PR list |
| 3 | MFA on every account in scope (git host, cloud, e-mail, DNS, registry, password manager) | admin console exports, quarterly access review |
| 4 | Critical security fixes released within `<7>` days, high within `<30>` days of being confirmed | corrective actions register |
| 5 | Customers told of a security incident that affects them within `<48 hours>` of confirming it | incident register |
| 6 | The client's server and cloud stacks available `<99.5 %>` a month; restore tested every quarter | uptime monitor, restore test log |
| 7 | 100 % of staff sign the policies and finish the security course every 12 months | HR Policies sign-off %, Learning completions |

## 3. Principles

- **Least privilege.** People and tokens get the access they need, for as long as they need it.
- **Two people for production code.** No one merges their own unreviewed change to `master` or releases alone,
  except an emergency fix that is reviewed afterwards (`06_CHANGE_MANAGEMENT.md`).
- **No secrets in code.** Keys live in a password manager, the CI secret store or the server's `.env`, never in git.
- **Customer data stays with the customer.** Dataviv does not copy customer production data to laptops, test sites
  or AI tools. When support needs data, the customer approves it and it is handled under `11_...`.
- **Secure by default.** The product refuses unsafe production settings; defaults are the safe choice.
- **Record and review.** Changes, releases, access and incidents leave a record that someone looks at.
- **Plan for failure.** Code, keys and hosted data have backups that are tested.

## 4. Roles and responsibilities

In a small team one person may hold several roles. The same person must not both write and approve the same change.

| Role | Who | Responsible for |
|---|---|---|
| Director (top management) | `<name>` | Approves this policy and the risk acceptance; gives budget; chairs the yearly management review |
| Information security owner | `<name>` | Runs the ISMS: risks, SoA, registers, internal audit planning, this pack, contact for auditors |
| Engineering lead | `<name>` | Secure development, reviews, scans, release approval, product vulnerability handling |
| Operations lead | `<name>` | Test site, cloud stacks, servers, backups, monitoring, keys |
| Support lead | `<name>` | Support process, support access approvals and logs, customer communication in incidents |
| People / HR | `<name>` | Screening, NDAs, onboarding and offboarding, training records |
| Privacy contact (DPO where required) | `<name, e-mail>` | Personal data questions, breach decisions with the security owner |
| Everyone | all staff and contractors | `12_ACCEPTABLE_USE.md`; report incidents at once |

## 5. The ISMS cycle

- Risks are assessed at least yearly and after a major change (`RISK_REGISTER.csv`, Registers → Risks).
- The SoA is updated when a risk or control changes.
- An internal audit covers the whole ISMS every 12 months (by someone who did not do the work audited).
- Management reviews the ISMS every 12 months (ISO 27001 clause 9.3) and records decisions.
- Findings become corrective actions with an owner and a date (Registers → Actions).

## 6. Compliance and exceptions

Breaking this policy is handled under `<Dataviv's disciplinary process / contract terms>`. An exception needs the
security owner's written OK, a reason, an end date, and an entry in the risk register.

## 7. Review

This policy and documents 03–12 are reviewed every 12 months and after a major change: a new hosting model, a new
country, a serious incident, a change in law.
