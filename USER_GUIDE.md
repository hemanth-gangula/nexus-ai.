# NEXUS AI user guide

NEXUS AI lets a team upload business data and documents, check data quality, clean data, analyse it, ask an AI questions about it, and turn the results into reports, alerts and automated workflows.

This guide walks through the app page by page. Button and page names are written **like this**, exactly as they appear in the app.

- [Getting started](#getting-started)
- [Roles: who can do what](#roles-who-can-do-what)
- [Overview](#overview)
- [Datasets](#datasets)
- [Dashboards](#dashboards)
- [Documents](#documents)
- [Reports and Alerts](#reports-and-alerts)
- [AI Agents](#ai-agents)
- [Automation](#automation)
- [AI observability (admins)](#ai-observability-admins)
- [Team, API keys, Audit log, Account](#team-api-keys-audit-log-account)
- [Notifications](#notifications)
- [Good to know](#good-to-know)

---

## Getting started

### Create an account
1. Open the app and choose **Create one** on the sign-in page.
2. Enter your full name, an organization name, your email and a password. The organization is created for you, and you are its owner.

### Join a team instead
If someone sent you an invitation link, open it. The page shows which organization you are joining and with which role.
- **New to NEXUS AI?** Register from that page. You join their organization; no separate organization is created for you.
- **Already have an account?** Sign in and accept. The organization is added to your account.

Invitation links work once, expire, and only work for the email address they were sent to.

### Forgot your password
Choose **Forgot password?** on the sign-in page and enter your email. You receive a one-time link to set a new password. Resetting signs you out on every device.

### Moving around
- The sidebar groups the pages into **Workspace**, **AI & automation** and **Organization**. Pages you don't have the role for are hidden.
- If you belong to several organizations, switch between them from the organization card in the sidebar. Everything you see belongs to the organization selected there.
- Press **Ctrl K** to jump to any page, dataset or document by name.
- The sun/moon button switches between dark and light mode.

---

## Roles: who can do what

Every member of an organization has one role. Each role can do everything the roles above it in this table can do.

| Role | Can |
|---|---|
| **viewer** | View data and ask questions: browse datasets, profiles, analytics and dashboards, chat with the AI, ask documents, download reports. |
| **analyst** | Upload and change data, reports, alerts: upload datasets and documents (and delete the datasets they uploaded), clean and transform data, save ML models, generate reports, save analyses and make dashboards, create alert rules, ask for an automation run (it waits for an admin). |
| **admin** | Manage people, approve automation, audit log: invite and remove members, delete any dataset, approve or dismiss automation requests, create API keys, connect Slack, see AI observability and the audit log. |
| **owner** | Everything, including managing other owners. |

Admins can give any role up to admin; only owners can make someone an owner. Role changes apply straight away, without signing in again.

---

## Overview

The first page after signing in. It shows:
- Your workspace at a glance: datasets, rows, documents and members.
- **Activity**: AI requests, answers, tokens used and files added, each compared with the previous period. Switch between 24h, 7 days and 30 days.
- **Usage over time** and **AI requests by type**: how much the AI is used, and by which feature.
- **Recent AI requests** (refreshes every 15 seconds) and **Recent datasets**.
- **API access**: the addresses an integration needs, with copy buttons.
- Shortcuts: **Upload data** and **Ask the AI agents**.

---

## Datasets

### Upload a dataset
Go to **Datasets** and drop a CSV or Excel file (`.xlsx`, or the older `.xls`) on the upload area (or click it to choose one). The default size limit is 100 MB.

If an Excel workbook has more than one sheet, the app lists them, each with its number of rows and columns and its first column names, and you choose one (empty sheets can't be chosen). The dataset is named after the file and the sheet, for example `budget.xlsx – Costs`, and its page shows which sheet it came from. To import another sheet, upload the file again. Old `.xls` workbooks (Excel 97–2003) work the same way.

**Uploading the same file twice:** if a file with exactly the same content is already a dataset in your organization, the app asks before uploading it again. It shows which dataset it is, how many rows it has, and when and by whom it was uploaded. Choose **Open** to go to it, **Upload anyway** to make another dataset with the same data (for example to clean it a different way), or **Cancel**. The check compares the content, not the name: a renamed copy is still caught, and a changed file under the same name isn't flagged. For a workbook it only counts the same sheet, so importing another sheet of the same file goes straight through. Clean / Transform results and deleted datasets don't count. Your browser fingerprints the file, so a large file isn't sent just to be checked.

Some systems export files with an `.xls` name that are really a CSV or a web page. The app says so ("This file isn't an Excel workbook…"); open the file in Excel, save it as `.xlsx` or CSV, and upload that.

While uploading, the app detects the file's encoding and each column's type (number, date, true/false, text). Rows that repeat an earlier row exactly, and entirely empty rows, are flagged and left out of the dataset: its row count, analytics, ML, Ask AI, reports and alerts all use the same remaining rows. Nothing is lost silently: the upload says what was flagged, the problems report lists those rows, and your original file is kept unchanged. When it finishes, the dataset appears in the list with its status.

If rows were flagged, the upload message says how many (for example "Flagged: 1 duplicate row, 1 empty row"). **Recent imports**, under the dataset list, shows your last 10 uploads with what was flagged. **Problems (CSV)** downloads a file you can open in Excel: one line per problem, with the row number as it appears in your file (the header is row 1), the problem, and that row's values. Anyone in the organization, viewers included, can download it.

### Import from a database or web API
Under the upload area, **Import from a database or web API** brings in a table without exporting a file first. Analysts and up can use it.

- **PostgreSQL**: paste the connection string your provider gives you (Neon, Supabase, Amazon RDS: `postgresql://user:password@host:5432/database`), or choose **Fill in host, user and password instead**. Then write the SELECT query that gives the rows you want. The query runs once, read-only, for up to 60 seconds; a query that changes data (DELETE, UPDATE, …) or more than one query is refused. A database user that can only read is safest.
- **Web API**: give the address, and a header if the API needs a key (for example `Authorization` with `Bearer your-key`, or `X-API-Key`). The app sends one GET request and reads JSON or CSV. It finds the list of records by itself (a plain list, or a list under `data`, `results`, `items` and the like); if the answer has several lists, say which in **Records are under** (for example `data.items`). Nested fields become columns such as `customer.name`.

**Preview** shows the columns and first rows without saving anything. **Import** makes a dataset like an uploaded file: it's profiled, flagged rows are reported, and every tab works on it. Its row says **from PostgreSQL** or **from Web API**, and Recent imports says where it came from. Passwords, connection strings and headers are used for that one import and never saved, so importing fresh data later means importing again. One import brings in at most 500,000 rows.

The server refuses addresses on private networks (such as `localhost` or `192.168.x.x`) in production, so it can only reach public databases and APIs. On your own machine (not production) they're allowed, so you can import from a local database.

Open a dataset to see its tabs: **Profile**, **Clean / Transform**, **Analytics**, **ML**, **Ask AI**, **Reports** and **Alerts**.

### Delete a dataset
Press **Delete** on a dataset's row. Before anything is deleted, the app says what goes with it, for example "Also deleted: 2 reports, 1 alert rule". Press **Delete dataset** to confirm, or **Cancel**. This can't be undone.

- **Deleted with it:** the file, its reports, report schedules, alert rules and their alerts, data chats, saved ML models, saved analyses (and their tiles on dashboards) and its Clean / Transform history.
- **Kept:** the upload in **Recent imports**, logged AI questions (AI observability) and AI agent chats.
- **Who can delete:** admins can delete any dataset; analysts can delete the ones they uploaded.
- **Made from other datasets:** if Clean / Transform made other datasets from this one, delete those first; the app names them.

An old link to a deleted dataset says "This dataset doesn't exist".

### Profile: how good is the data?
**Profile** describes the file you uploaded, flagged rows included, so its row count can be higher than the dataset's. It gives a **Quality score** made of three parts you can inspect separately: completeness (missing values), uniqueness (duplicates) and consistency (values matching their column's type). Each part explains how it was calculated.

Below the score, a table shows each column's type, % missing, number of distinct values and outliers.

**How the values are spread** has a small chart for every column:
- **Numbers** are counted in round ranges, such as 0–9 and 10–19, or "5 to under 10" for decimals. A number column with only a few different values, such as a count of support calls, gets one bar per value. The line above the chart gives the range, the median and any outliers, for example "32 outliers (above 3.5)".
- **Dates** are counted by day, month, year or decade, depending on how far they span. Periods with no rows stay in as gaps, so missing months stand out.
- **Text and true/false** show the most common values, largest first, with counts. With more than 10 values, the line above says how many rows the rest cover.
- **Names and IDs**, where nearly every value is different, get no chart, because every bar would be 1. The line says so.

Missing values aren't drawn. The line above each chart says how many there are. Hover a bar to see its count and share of rows. **Show as table** lists the same numbers.

### Clean / Transform
Build a list of cleaning steps, preview them, then apply them. Each step reads like a sentence you fill in:

- **Filter rows**: keep rows where a column *is*, *is not*, *is greater than*, *is at least*, *is less than*, *is at most* or *contains* a value, or *is empty* / *is not empty*.
- **Fill missing values**: fill empty cells with the average, the median, the most common value, or a value you type.
- **Tidy text**: trim spaces and make letter case consistent (lower, UPPER or Title).
- **Change type**: treat a column as a decimal or whole number, text, a date, or yes/no. Values that can't be converted become empty.
- **Rename column**: give a column a new name.
- **Remove duplicates**: remove rows that are exact copies of another row.
- **Group and summarise**: one row per group, with the total, average, count, smallest or largest of a column.
- **Join another dataset**: add columns from another dataset in your organization, matching rows on a key, for example sales `region` with a targets file's `Region`. Choose the dataset; if the two have a column with the same name (ignoring case), it's picked as the key. Add **match on another column too** to match on several (region and month). Choose which rows to keep: *every row of this dataset* (rows with no match get empty cells), *only rows that match*, or *every row of both datasets*.
  - Numbers and text match each other (`7` matches `"7"`); empty keys never match.
  - The other dataset's key column isn't repeated. If one of its columns has a name this dataset already uses, it gets the other dataset's name on the end (`revenue_targets`).
  - If the other dataset repeats a key, matching rows appear once for each repeat; the step's summary says so. A join that would make more than a million rows is refused.

1. Add steps and fill in their settings. Steps run from top to bottom; use the arrows to reorder them. Later steps see the columns earlier steps produce, so after renaming `region` to `area` you group by `area`. A step that isn't complete says what's missing, and Preview waits until every step is complete.
2. **Preview** shows the first 20 rows of the result and the row count before and after. Nothing is saved.
3. **Apply (creates a new dataset)** saves the result as a new dataset, under a name you choose or a generated one. It needs analyst access. **The original is never changed.** To undo, simply keep using the earlier dataset.

**Transformation history** lists every step applied, with row counts before and after.

### Analytics
Choose a **Metric column** (a number such as revenue). Optionally choose **Group by** (such as region) and a **Date column**. Then press **Compute**.

You get totals and averages, a breakdown by group with a chart, and, with a date column, the change from the previous period. **Biggest contributors to the change** shows which groups moved the most. This shows correlation only; it doesn't prove what caused the change.

**Chart builder** draws any of eight charts from the dataset. Pick a type, fill in its columns and press **Draw chart**:

- **Bar**, **Line** and **Pie** summarise first: one bar, point or slice per group, showing the total, average, count of rows, smallest or largest of a number column. Bar and line can be split by another column (one color each).
- **Histogram**: how one column's values are spread; the slider sets the number of bars.
- **Scatter**: two number columns against each other, to see whether they move together.
- **Box**: the median, range and outliers of a number column, optionally per group.
- **Heatmap**: how many rows fall in each pair of values, such as region and product.
- **Correlation**: how every pair of number columns moves together (−1 to 1).

Each type starts with sensible columns (Line picks the date column). If something's missing, the builder says what, and the chart gets a plain heading such as "Total revenue by region".

**Saved analyses** keep a KPI or chart you'll want again. After **Compute** or **Draw chart**, press **Save**, keep or change the suggested name, and press **Save** again (analyst access). The list at the top of the page shows them:

- **Open** fills in the settings and runs it again. A saved analysis keeps its settings, not its numbers, so it always shows the dataset's current values.
- The address changes to a link for that analysis (`…/analytics?analysis=…`). The link button copies it, so a teammate can open the same view.
- **Rename** and **Delete**: for whoever saved it, and admins. Two analyses on one dataset can't share a name.
- **From other datasets with the same columns**: analyses saved on another dataset whose columns this one also has, such as last month's upload. **Run here** runs one on this dataset.
- Saving runs the analysis once first, so one that doesn't work (a missing or non-number column) isn't saved.
- The grid button on a row adds it to a dashboard: pick one of yours, or type a name to start a new dashboard with it. A row on a dashboard says "on 1 dashboard"; deleting it also takes it off.

### ML (machine learning)
- **Prediction**: predicts one column from the others. Choose the column in **Predict**, for example `churned`, and press **Train and test**.
  - **What it can predict**: a yes/no or a category (will this customer leave? which plan will they pick?) or a number (how much will they spend?). The app tells which from the column.
  - **Honest scores**: the model learns from 75% of the rows and is tested on the other 25%, which it never saw. Every score is shown next to a baseline that always guesses the most common answer (or the average), so you can see whether the model is actually useful. For a yes/no column you also see how many of the "Yes" rows it finds (recall), how many of the rows it flags really are "Yes" (precision), and the AUC (0.5 is guessing, 1 is perfect).
  - **Methods**: **Auto** tries logistic or linear regression and a decision tree, and uses the one that does best on the tested rows. The table shows all of them and the baseline.
  - **What drives it**: each input column, ranked by how much worse the predictions get when that column is shuffled, with a plain sentence from the data, for example "Yes for 42% of rows with Month-to-month, 26% overall".
  - **Input columns**: by default every usable column. Columns that are different in every row (names, IDs) and dates aren't used; the app lists them and says why. Pick columns to use only those.
  - **Download predictions**: every row with its prediction (and, for yes/no, the chance of "Yes") as a CSV. To score new rows, for example current customers who haven't left yet, upload them as a dataset with the same columns and choose it under **Another dataset**.
- **Forecast**: predicts the next periods of a number over time. Before forecasting, the app tests itself on recent past periods it held back, and shows how accurate it was. It needs at least 4 periods of history and refuses with fewer, rather than guess. **Compare methods** ranks the forecast against two simple baselines on the same past data.
- **Anomaly Detection**: pick several columns to find unusual rows.
- **Segmentation**: groups similar rows (for example, customers) and explains each group, with a score for how well separated the groups are.

Analysts can **Save model**. **Saved models** keeps every version with its settings and accuracy, and saved predictions can be compared side by side. You can compare saved forecasts side by side, and use **Check accuracy** to compare a saved forecast with the real values in a newer upload.

### Ask AI (chat with a dataset)
Ask questions in plain language, such as "What was total revenue by region?". Starter questions are suggested from the dataset's own columns, and you can ask follow-ups ("now only Widget A"). Chats are saved; start another with **New chat**.

- **Questions**: the AI writes a database query, the app checks that it only reads data, runs it on this dataset only, and explains the result. You can open the query and the result table.
- **Changes** ("remove duplicate rows", "fill missing prices with 0"): the AI proposes cleaning steps and shows a preview on a copy. Nothing changes until an analyst presses **Apply change**, which creates a new dataset; the original is kept.

Under every answer you see its **automatic checks**, for example whether every number in the explanation traces back to the data. A number also counts as traced if it is the difference or percentage change between two numbers the answer has already traced, such as "0.3 million below" after "5.1 million" and "4.8 million". You can rate an answer **👍 Yes** or **👎 No** and leave a comment. Only the person who asked can rate an answer; admins see the ratings in AI observability.

### Reports (per dataset)
Choose PDF, Excel, CSV or JSON and press **Generate report**. The report contains the dataset's summary statistics and key figures. Generated reports are listed with a **Download** button.

**Scheduled reports** (analysts): choose the format and columns, then press **Schedule this report**. Pick every day, every week (and which day) or every month (day 1 to 28), and a time. The time is in your own time zone, which the form shows. Each run adds a report to the list, marked **Scheduled**, and sends you a notification. On each schedule:
- **Run now** makes the report straight away; the schedule doesn't change.
- **Pause** / **Resume**. Resuming starts from the next scheduled time; runs missed while paused aren't made up.
- **Delete** removes the schedule. Reports it already made are kept.

Everyone in the organization can see the schedules. Only the person who made one, or an admin, can change it. A report runs with its creator's access: if they leave or are no longer an analyst, the schedule pauses and says why. If the server was off at a scheduled time, it makes one report when it's back, not one for every missed time.

### Alerts (per dataset)
Create rules that watch the data:
- **Threshold**: a total or average of a column compared with a value, for example "total revenue below 10,000" or "average discount above 0.3".
- **Anomaly**: tell me when unusual rows appear in the chosen columns.

Rules are checked automatically every 15 minutes (the default), and on demand with **Evaluate now**. When a rule triggers:
- every member gets an in-app notification;
- the people chosen as the rule's email recipients get an email;
- if Slack is connected and the rule has Slack on, a message is posted.

A triggered alert isn't repeated while it is still open. **Acknowledge** it when someone is looking at it, and **Resolve** it when it's dealt with. Rules can be paused, resumed or deleted.

---

## Dashboards

A dashboard puts saved KPIs and charts on one page, from as many datasets as you like, such as a weekly review with revenue from the sales file and costs from the finance file.

1. Save the KPIs and charts you want on each dataset's **Analytics** tab (see *Saved analyses*).
2. Open **Dashboards** in the sidebar, press **New dashboard**, and give it a name (and a description if you like).
3. Press **Add tile** and add saved analyses. The list shows every saved analysis in the organization, grouped by dataset, with a search box.

Or, from a saved analysis on the Analytics page, press the grid button and pick a dashboard.

- **Every tile runs live**: it computes its KPI or chart from its dataset's current data each time the dashboard opens. **Refresh** runs them all again.
- **Arrange** with the arrow buttons; the expand button makes a tile full width (two tiles fit side by side otherwise). The ✕ takes a tile off; the saved analysis stays.
- The open button on a tile takes you to the Analytics page with that analysis open.
- **Rename** (pencil) and **Delete** (bin) for whoever made it and admins. Everyone in the organization can look at every dashboard.
- A dashboard holds up to 24 tiles, and each saved analysis once.
- A tile goes when its saved analysis or its dataset is deleted.

---

## Documents

### Upload documents
Drop PDF, Word (DOCX), TXT or CSV files on **Documents**. Each one is split into passages and indexed for search. Page numbers are kept, so answers can point at the page.

### Ask your documents
Type a question and press **Ask**. The AI answers **only** from the passages search finds, and marks each claim with a citation like [1]. Click a citation to highlight the passage it came from. Sources the answer didn't use are marked **Not cited**.

**Questions across several documents.** A question such as "Was third-quarter revenue above or below the budget?" needs the quarterly review and the budget. Every document relevant to the question gets at least one passage, so one long document can't push the others out. The answer says which document each point comes from, and if two documents give different figures for the same thing, it gives both, each with its document, instead of picking one. When an answer uses more than one document, a box under it lists them and which citations came from each.

**Choosing documents.** Above the question, **All documents** is selected by default. To ask only some of them, click their names (up to 10). With two or more chosen, each one gets at least one passage, even if it scores low for the question. Click **All documents** to go back.

If the documents don't contain the answer, it says so instead of guessing. If a document contains text that tries to give the AI instructions, that text is treated as part of the document, not obeyed.

The same automatic checks and 👍/👎 feedback appear under each answer.

### Search excerpts
**Search excerpts** shows the matching passages themselves, ranked, with their document and page, without an AI answer.

### Search quality
**Search quality** (from the Documents page) measures how well search finds the right passages for your own documents.
1. Add test questions, each with a phrase the right passage contains.
2. **Run evaluation** scores search (hit rate, recall, precision, MRR, nDCG) and compares it with three simpler methods on the same questions.

Results are kept, so you can see whether search improves as documents change.

---

## Reports and Alerts

- **Reports** (sidebar) lists every report in the organization, scheduled ones included. Filter by dataset or format, and download. To schedule one, use a dataset's Reports tab.
- **Alerts** (sidebar) shows the open alerts from every dataset, with **Acknowledge** and **Resolve**, and every rule with **Check now**, **Pause** and its email recipients.
- **Slack** (on the Alerts page, admins): paste a Slack incoming-webhook address, press **Connect**, then **Send test message** to check it. Each rule then has its own Slack on/off switch.

---

## AI Agents

**AI Agents** is a chat with a team of specialist AIs, for questions that need more than one skill, for example "Why did revenue drop last month and what should we expect next quarter?". Optionally choose a dataset at the top of the chat, type a question and press Enter (Shift+Enter for a new line), or pick one of the suggested questions.

A supervisor decides which specialists to use: data quality, data queries, business figures, forecasting, document research or automation. Each answer keeps facts, predictions, assumptions and recommendations apart. Under it, **How the team worked** lists each step, how long it took and whether it succeeded.

You can ask follow-ups such as "and which one was lowest?". The team rewrites a follow-up into a full question from the conversation and shows it as "Understood as: …", so you can check it read you right. Chats are saved, and only you can see them. **Your chats** (on the left on wide screens, or the picker at the top of the chat on small ones) lists them; open one to carry on, or delete it. **New chat** starts another. Coming back to the page reopens the chat you had open. If your organization has an AI data retention period, chats with no new question in that period are deleted.

If the question asks for a workflow ("send the weekly report"), the automation specialist records a **request** but never runs it. An admin can press **Approve & run** on the request card, or handle it on the Automation page (**Open Automation**).

---

## Automation

**Automation** connects NEXUS AI to n8n, a workflow tool. The page shows whether n8n is connected. The available workflows are a dataset quality check, a revenue threshold alert, a weekly PDF report and asking the AI agents.

- **Admins** press **Run now**. The workflow starts in n8n, and its result appears in **History**.
- **Analysts** press **Request run**. Nothing is sent; the request waits in **History** for an admin.
- Pending requests show who asked for them, including requests made through the AI agents. An admin can **Approve & run** a request, or **Dismiss** it with an optional reason. The person who asked can **Withdraw** their own request. Dismissed and withdrawn requests stay in the history with who decided and why, and the requester is notified when someone else dismisses theirs.

Nothing is ever sent to n8n without an admin's approval.

**History** lists every run, in both directions, with its status and any error. Workflows can report back to NEXUS AI. For example, n8n can post a notification, check the alert rules, or generate a report. These calls use an API key (see below) and are recorded too.

---

## AI observability (admins)

**AI observability** shows how well the AI is doing:

- **Models**: which AI models are configured and available, in the order they are tried. If one hits its usage limit, the next one is used.
- **Tiles and charts**: questions per day, how many answers passed their automatic checks, how many numbers traced back to the data, ratings, speed and usage.
- **Recent AI questions**: filter by **Needs review**, **Dataset assistant**, **Agent team** or **Document Q&A**, and open one to see every model call behind it.
- **Evaluations**: run a fixed set of test questions against the live model and score the answers. Choose **Data questions** (11 questions on a sample sales dataset, including 3 unsafe requests that must be refused) or **Document answers** (13 questions on 5 sample company documents; answers must cite the right document, say when the documents don't have the answer, and ignore instructions hidden in a document). Each run uses model requests from your AI quota and is kept, so runs can be compared over time.
  - **Run automatically**: for the chosen test set, pick every day, week or month and a time (in your time zone), then **Save**. Scheduled runs are marked *scheduled* in the list. If a scheduled run passes fewer questions than the run before it, or fails, every admin gets a notification, so you notice when answers get worse (for example after the AI provider changes its model). Choose **Off** and **Save** to stop. Mind the quota: Data questions uses about 20 model requests a run, Document answers 13.
- **Data retention**: choose how long questions and answers are kept (or keep them). Older text is removed every hour; counts, speed and quality numbers stay. **Apply now** removes old text immediately.

---

## Team, API keys, Audit log, Account

### Team
- See all members and their roles. Admins can change roles (**Save**) and **Remove** members; anyone can **Leave**. An organization always keeps at least one owner.
- **Invite someone**: enter their email and role, then **Create invite link** and send them the link yourself. Open invitations can be revoked.
- Admins and owners can rename the organization.

### API keys (admins)
API keys let other tools, such as n8n, use NEXUS AI as your organization. Create a key with a name, a role (**Viewer**, **Analyst** or **Admin**, never higher than your own) and an expiry.

The full key is shown **once**: copy it, store it somewhere safe, then press **I’ve saved it**. **Revoke** a key to stop it working immediately.

### Audit log (admins)
A record of important actions: sign-ins (including failed ones), member and role changes, uploads, deletions, approvals, dismissals, API keys, AI evaluations and more. Each entry shows who did it, when, and from which IP address. Filter by kind of activity and page through with **Newer** / **Older**.

### Account
- See the organizations you belong to.
- **Change password**: this signs you out on your other devices.
- **Sign out of all devices**.

---

## Notifications

The bell at the top shows notifications for you. For example:
- an alert triggered;
- a report is ready;
- someone joined through your invitation;
- your automation request was dismissed.

Click one to go to the related page. Use **Mark all read** to clear them.

---

## Good to know

- **Your data stays in your organization.** Every page and every AI question only sees the selected organization's data. The dataset AI only ever sees the one dataset you are asking about.
- **Nothing is overwritten.** Cleaning and AI changes always create a new dataset.
- **The AI can say no.** It refuses anything that would change or delete data, says when the documents or data don't contain an answer, and you can always see the query or passages an answer came from.
- **Some features depend on what your administrator has set up**:
  - AI features need an AI provider key.
  - Emails (alerts, password reset) need an email provider; without one, nothing is sent.
  - Slack needs a webhook.
  - Automation needs a running n8n.

  When something isn't set up, the page says so instead of failing silently.
- **Limits**: to keep the service fair, sign-in attempts, AI questions and other requests are rate-limited per minute. Evaluation runs are limited to 5 per hour. If you hit a limit, the message says when you can try again.
