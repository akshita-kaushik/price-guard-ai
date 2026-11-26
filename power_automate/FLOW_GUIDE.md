# Build the Power Automate flow in the browser (Mac-friendly)

Power Automate cloud flows are built entirely in the browser at **https://make.powerautomate.com**, so a Mac is fine.
Sign in with your **FAU Microsoft account**. If Power Automate isn't enabled for your account, ask FAU IT or use any
work/school Microsoft 365 account you have access to.

This **file-based setup uses only standard connectors** (OneDrive, Excel Online, Approvals, Outlook): no premium licence,
no AI Builder credits, no server needed. The AI summaries are already written into the Excel file by the Python engine.

## 0. Preparation (5 min)
1. Run `python run_all.py` on your Mac.
2. Open **OneDrive in the browser** and create a folder `PriceGuard`.
3. Upload `output/power_automate/PriceGuard_Run.xlsx` into it.
   The file holds three **Excel tables**: `tblMarketSummary`, `tblOpenExceptions`, `tblRunInfo`.

## Flow: "PriceGuard Monthly Approval"
Create → **Instant cloud flow** (manual trigger, easiest for the demo), or **Scheduled cloud flow** (monthly, like at Zeiss).

| # | Action (search for this name) | Settings |
|---|---|---|
| 1 | **Manually trigger a flow** *(or Recurrence: 1 month)* | – |
| 2 | Excel Online (Business) → **List rows present in a table** | Location: OneDrive for Business · File: `/PriceGuard/PriceGuard_Run.xlsx` · Table: `tblMarketSummary` |
| 3 | Control → **Apply to each** | Input: `value` from step 2 |
| 3a | Approvals → **Start and wait for an approval** (inside the loop) | Type: *Approve/Reject – First to respond* · Title: `PriceGuard: @{items('Apply_to_each')?['market']} – @{items('Apply_to_each')?['open_exceptions']} open exceptions` · Assigned to: **User email** from the trigger (⚡ dynamic content), which guarantees a valid user in your organisation · Details: the `ai_summary` column |
| 3b | Control → **Condition** | `Outcome` is equal to `Approve` |
| 3c | (inside both branches) Excel Online → **Update a row** | Table `tblMarketSummary` · Key column: `market` · Key value: current item's `market` · `approval_status`: `Approved` or `Rejected` |
| 3d | Notifications → **Send me a mobile notification** *(or Office 365 Outlook → Send an email (V2) if your account has a mailbox)* | To: you · Subject: `PriceGuard: @{items('Apply_to_each')?['market']} @{outputs('Start_and_wait_for_an_approval')?['body/outcome']}` · Body: the `ai_summary` + the approver's comment |
| 4 | *(optional)* Power BI → **Refresh a dataset** | Only if you published the Power BI report to a workspace |

**Error handling (shows you know best practice):**
- Put steps 2–4 inside a **Scope** called *Main*.
- Add a second action (Teams **Post message in a chat or channel**, or **Send an email**) and set **Configure run after** → *has failed* and *has timed out* → it notifies you.

**For the demo,** set "Apply to each" to run only for the first 2–3 markets: add a **Filter array** before it (`critical` is greater than 0), or use `take(body('List_rows_present_in_a_table')?['value'], 3)`. Otherwise you get one approval per market.

## Run it
1. Click **Test → Manually** → Run.
2. Open **Teams → Approvals**, or your Outlook: you'll see one approval per market with the AI summary. Approve one, reject one.
3. Open the Excel file in OneDrive: `approval_status` now shows *Approved* or *Rejected*.
4. Check **Run history**: every step is green.

## Advanced (optional): call the Python engine from the flow
The API (`uvicorn priceguard.api:app --app-dir src`) offers `POST /runs`, `GET /markets` and `POST /markets/{market}/decision`.
To reach your Mac from the cloud you need a tunnel (e.g. VS Code **Ports → Forward a Port → Public**), and the
**HTTP** action is a **premium** connector. The file-based flow above shows the same process without these requirements.

## Talking points
- **Same pattern as at Zeiss** (trigger → check → approval → write back → refresh → confirm), with an AI layer before the approval.
- **The AI never decides alone:** it closes only exceptions it can explain with an approved campaign, and everything else goes to a person.
- **Standard connectors only:** cheaper and easier to roll out.

## Lessons learned while building it (troubleshooting)
| Symptom | Cause | Fix |
|---|---|---|
| Approval fails: *"Required field … must contain valid users in the organization"* | Typed email isn't the account's sign-in address | Set **Assigned to** = **User email** from the trigger, or pick yourself from the people suggestions |
| Outlook connector fails / Outlook shows *"UserHasNoMailboxAndNoLicenseAssigned"* | The account has no Exchange mailbox (common for university accounts) | Use **Send me a mobile notification** or a Teams message; answer approvals in **Teams → Approvals** |
| *"Failed to create OAuth connection: Connection not found"* | Connection created inside the designer failed | Create it under **Connections → + New connection**, then **Change connection** in the action |
| **Update a row** fails: *"No row was found with Id 'items(…)'"* | The formula was entered as plain text | Delete it, click **fx**, paste the expression; it must show as a purple **fx chip** |
| Excel file not found in the picker | File uploaded to a personal OneDrive or another account | Upload via office.com with the same work/school account; Location = OneDrive for Business |
| Approval step keeps "running" | It waits for a human response (by design) | Answer it in Teams → Approvals, or Power Automate → Approvals → Received |
