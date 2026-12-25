# PRISM product guide

PRISM shows a company what it spends on cloud, data and AI services, in one place. It warns before
a budget is exceeded, points out waste, and emails a report after every month.

- [Who it is for](#who-it-is-for)
- [What it solves](#what-it-solves)
- [How it works, step by step](#how-it-works-step-by-step)
- [Supported providers](#supported-providers)
- [Features](#features)
- [People and access](#people-and-access)
- [Sign-in](#sign-in)
- [Email](#email)
- [Security](#security)
- [Reliability](#reliability)
- [Where the numbers come from](#where-the-numbers-come-from)
- [Limits to know about](#limits-to-know-about)
- [Not included yet](#not-included-yet)
- [Words used in the app](#words-used-in-the-app)

## Who it is for

| Person | What they get |
|---|---|
| Finance | One monthly total they can trust, a report by email, and an export for spreadsheets |
| Engineering leads | Which service, account or team caused a change, and what to fix first |
| Platform or cloud team | Unused resources, purchase advice, failed syncs |
| Management | View-only access to a dashboard that needs no explanation |

One person sets PRISM up as the admin and invites the others, usually with view-only access.

## What it solves

| Problem | What PRISM does |
|---|---|
| Every provider has its own bill, console and date rules | Puts them side by side per day, in US dollars |
| Overspend is noticed when the invoice arrives | Alerts at 75, 90, 100, 125 and 150% of a budget, and when the forecast passes it |
| Nobody knows which team a cost belongs to | Allocation rules assign spend to a team, product or environment, also for past costs |
| Savings advice is spread over several consoles | One list, sorted by what it could save |
| AI spend grows outside the cloud bill | OpenAI and Anthropic are connected like any other provider |
| Month-end reporting is manual | An HTML report is stored for each finished month, and emailed if you schedule it |

## How it works, step by step

```mermaid
flowchart LR
  A[Create a workspace] --> B[Copy the permissions into your cloud]
  B --> C[Enter the credentials]
  C --> D[PRISM tests and saves them]
  D --> E[First sync]
  E --> F[Dashboard]
  F --> G[Budgets and alerts]
  F --> H[Recommendations]
  F --> I[Monthly report]
```

1. **Create a workspace.** Sign up with an email and password, or with single sign-on if it is set
   up. You become the owner.
2. **Add a connection.** Press **Add connection** and choose the platform. The same form has links
   to the right pages of the provider, the read-only permissions to copy, and the credential fields.
   **Test and save** tries every permission first. If one is missing, nothing is saved and the form
   lists what to add.
3. **First sync.** Up to 13 months of past costs are loaded, as far as the provider keeps them. After that every account syncs by itself, every 6 hours
   unless the server is set differently, and whenever someone presses **Sync**.
4. **Add more connections.** Any number, also several of the same provider: five AWS accounts and
   two Google Cloud projects, for example. The same account cannot be added twice, so nothing is
   counted double.
5. **Set a budget**, for a provider, an account or a service.
6. **Invite people.** They get a link and see the workspace with the access you chose.
7. **Schedule the monthly report.** Choose who receives it.

The dashboard lists the setup steps that are still open until all are done.

## Supported providers

| Provider | Costs are read from | What you create on your side |
|---|---|---|
| AWS | Cost Explorer | A read-only role that PRISM assumes. No access keys. |
| Azure | Cost Management | A service principal with the Cost Management Reader role |
| Google Cloud | Billing export in BigQuery | A service account that reads the export |
| Oracle Cloud | Usage reports API | A user with an API key and a read-only policy |
| Snowflake | Account and organization usage | A service user with key-pair sign-in |
| Databricks | Billing system tables | A service principal with an OAuth secret |
| OpenAI | Organization costs API | An admin key |
| Anthropic | Organization cost report API | An admin key |

An AWS payer account can bring in its member accounts, or leave them out if you connect them
separately. PRISM can generate the key pair for Snowflake and Oracle in the browser; the public half
goes into the copyable script.

## Features

The menu has seven entries. Pages that belong together share one entry and show as tabs.

| Menu | Tab | What you can do |
|---|---|---|
| **Dashboard** |  | See spend this month against the same days last month, the month-end forecast, possible savings, open alerts, daily spend and the biggest services |
| **Costs** | Overview | Pick a month, provider and account. Switch between billed and amortized cost. See spend per day, account and service. Export a CSV with FOCUS column names. |
|  | Allocation | See spend by team, product or any other tag, and how much belongs to nobody. Add a rule such as "account is Data science counts as team: Data". |
|  | Unit costs | See what one order, user or request costs. Add a metric and enter how many there were. |
|  | Forecast | See where each provider will end the month, and how accurate earlier forecasts were |
| **Savings** | Recommendations | Work through provider advice, unused resources, unusual increases and steady compute that a commitment would make cheaper. Mark each as done or dismiss it, and reopen it if you change your mind. |
|  | Commitments | See AWS reserved instances and savings plans, how much of each is used and when it ends |
|  | Resources | See machines, disks and warehouses, with unused ones marked |
|  | Scorecard | See seven measures of how well cost is managed, each with a target |
| **Alerts & budgets** | Alerts | Acknowledge or snooze alerts about budgets, forecasts, sudden increases, failed syncs and ending commitments. They also go to email, Microsoft Teams and Slack. |
|  | Budgets | Set a monthly limit and see how much is left |
| **Reports** |  | Open any stored month, download it as HTML or PDF, or email it. Add your company name and logo with **Branding** |
| **Connections** |  | Add, test, sync, edit and delete connections, and see why a sync failed |
| **Settings** | Organization | Set the name and timezone |
|  | Team | Invite people, change their access, remove them |
|  | Notifications | Choose where alerts go and connect a mailbox |
|  | Sign-in | Check the sign-in rules and single sign-on |
|  | Integrations | Manage API keys and webhooks |
|  | Activity | See who changed what |
|  | Profile | Change your name and password |

The month you pick in Costs stays the same when you change tabs.

Open pages update by themselves when a sync finishes, an alert fires or a report is ready. The app
works on desktop, tablet and phone, in light and dark. Every chart has labels, a tooltip and a
table view.

Deleting, disconnecting or removing something always asks first. Everything else saves at once.

For other systems there are scoped API keys, signed outbound webhooks and a REST API. See the
[backend catalog](prism-backend/backend.md).

## People and access

| | Viewer | Editor | Admin | Owner |
|---|:-:|:-:|:-:|:-:|
| See costs, reports, alerts, recommendations | ✓ | ✓ | ✓ | ✓ |
| Set budgets, handle alerts and recommendations, manage allocation rules | | ✓ | ✓ | ✓ |
| Delete budgets, connect accounts, invite people, send reports, change settings | | | ✓ | ✓ |
| See the activity log | | | ✓ | ✓ |

The owner is the person who created the workspace and cannot be removed by an admin. A person can
belong to several workspaces and switch between them. Access is checked on the server for every
request, so a change takes effect at once.

## Sign-in

Email and password works without any setup. Single sign-on is optional; a button appears for each
one that is configured.

| Option | Settings |
|---|---|
| Microsoft (Entra ID) | `MICROSOFT_*` |
| Google | `GOOGLE_*` |
| Any OpenID Connect provider, such as Okta, Auth0 or Keycloak | `OIDC_*` |

The server settings can also:

- allow only certain email domains for single sign-on (`SSO_ALLOWED_DOMAINS`)
- put new colleagues straight into one workspace as viewers (`SSO_AUTO_JOIN_ORG_ID`)
- turn passwords off (`PASSWORD_LOGIN_ENABLED=false`)
- stop strangers from creating workspaces (`SIGNUP_ENABLED=false`)

**Settings > Sign-in** shows what is on, and the redirect address to copy for each provider.

## Email

Reports, alerts and invites are sent through Microsoft Graph or, if that is not set up, Amazon SES.

- **For one workspace:** an admin connects a Microsoft 365 mailbox under **Settings >
  Notifications**. The secret is stored encrypted, and a test email confirms it works.
- **For the whole server:** set `MS_GRAPH_*` or the SES settings.

Without email everything else still works, and the app says so where it matters.

## Security

| Area | What is in place |
|---|---|
| Cloud access | Read-only permissions. AWS uses a role with an external ID, so no AWS keys are stored. |
| Stored secrets | Encrypted with AES-256-GCM. Never returned by the API or written to logs. |
| Separation | Every query is limited to the workspace of the signed-in person |
| Sessions | 15-minute access tokens, single-use refresh tokens, and all sessions ended after a password change |
| Single sign-on | Signed tokens are verified, with state and nonce checks and a one-time code |
| Guessing | Limits per address, and a pause per email after repeated failures |
| Input | Checked on the server for every field. Unknown credential fields are refused. |
| Outgoing calls | Webhook addresses that point into private networks are refused |
| Browser | Content security policy, no embedding in other sites, HTTPS enforced outside development |
| Record | Sign-ins and changes are kept for 400 days under **Settings > Activity** |
| Safe start | A production server refuses to start with example secrets or without HTTPS |

The operator still has to provide HTTPS, database backups and a safe place for the server settings.

## Reliability

- Each account syncs on its own. If one fails, the others continue, the last good data stays, and an
  alert says what to fix.
- Calls to providers are retried when the provider is busy, and stop at once when the credentials
  are wrong.
- The last days are read again at every sync, because providers correct their figures for days
  afterwards. Reading a day again replaces it, so nothing is counted twice.
- Scheduled work runs once, even with several servers, and catches up after downtime.
- PRISM keeps working without Redis; pages are then a little slower.
- `/health` reports the state of the database and Redis. Every response carries a request number
  that also appears in the logs.
- A new provider needs one connector file, one credential definition and one registry entry, with no
  database change. The steps are in
  [registry.py](prism-backend/src/services/connectors/registry.py).

## Where the numbers come from

- **Currency:** US dollars. Other billing currencies are converted.
- **Days:** UTC calendar days, like the providers' own reports.
- **Totals:** everything the providers have sent so far. No provider gives a final bill for today.
- **Compared with last month:** complete days only, against the same days last month, for each
  connection by itself. A slow provider therefore never looks like a saving.
- **Forecast:** the complete days so far, plus their average for the rest of the month. It needs
  three complete days. Sudden-increase alerts and savings advice also use complete days only.
- **Monthly report:** if a provider is still sending last month's costs on the send day, PRISM
  waits, until day 7 at the latest. A report sent with days missing says so at the top.

How long each provider needs before a day is complete:

| Provider | A day counts as complete | What the provider says |
|---|---|---|
| AWS | After 2 days | Updated about once a day. Estimates until the invoice |
| Azure | After 2 days, 4 when it is slow | 8 to 24 hours, up to 72 for pay-as-you-go |
| Google Cloud | After 2 days, 5 when it is slow | Usually a day, no guarantee |
| Oracle Cloud | After 3 days | Up to 48 hours |
| Snowflake | After 4 days | Up to 72 hours |
| Databricks | After 2 days | Usually within 12 hours |
| OpenAI, Anthropic | The next day | Within minutes |

- **Possible savings:** estimates. Some overlap, so the real total can be lower.
- **Amortized cost:** spreads upfront commitments over their term, where the provider reports it.

## Limits to know about

- The test names each missing permission for AWS, Azure, Google Cloud and Snowflake. For Oracle Cloud,
  Databricks, OpenAI and Anthropic it reads costs once and shows the provider's own error.
- AWS charges $0.01 per Cost Explorer request, so one test of an AWS connection costs about $0.05.
- PRISM reads costs. It never changes, stops or buys anything in your cloud.
- It is near real time, not live: providers publish costs hours later, and corrections can take days.
- Databricks spend uses list prices less the discount you enter, because the contract price is not
  in the billing tables.
- Azure Databricks is already in the Azure bill. Connect one of the two, not both.
- Commitments are read from AWS only.
- With all eight providers in one chart, some colours look alike to color-blind readers. The labels,
  tooltip and table view carry the same information.

## Not included yet

Ideas that other FinOps products offer and PRISM does not:

- Kubernetes cost per namespace
- SaaS licences such as Microsoft 365 or Datadog
- SCIM, which adds and removes people from your directory automatically
- SAML sign-in. Most identity providers also offer OpenID Connect, which works.
- Automatic fixes in the cloud. This would need write access.

## Words used in the app

| Word | Meaning |
|---|---|
| Workspace | One company's data and people |
| Account | One connected AWS account, Azure subscription, Google Cloud export and so on |
| Sync | Reading new costs from a provider |
| Budget | A monthly limit that triggers alerts |
| Commitment | A discount in return for promised usage, such as a savings plan |
| Allocation | Deciding which team or product a cost belongs to |
| FOCUS | An open standard for the column names of billing data |

To install and run PRISM, see [Guide.md](Guide.md).
