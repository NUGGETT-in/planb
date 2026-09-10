# getting whatsapp campaign names into the audit

The stats api gives us numbers but no names or channels. The campaigns/search
api names only push, sms and email campaigns. For whatsapp and connected-app
campaigns, the one documented route is the **campaign report export** — and it
needs a human to create the export in the dashboard first, which is exactly how
our capture rules like it.

## one-time dashboard steps (~2 minutes)

1. In the MoEngage dashboard: **Reports → Campaigns → + New report** (or All
   Campaigns → Export → Advanced).
2. Step 1 — name the report something short, e.g. `planb_aug` (letters first,
   no spaces). Select **all channels** and the date range you collected
   (max 90 days).
3. Step 2 — make sure at least **Campaign ID, Campaign Name, Channel, Status**
   are included. Format: **CSV**.
4. Step 3 — schedule **one-time, immediate**, delivery **REST API**,
   compression zip.

The generated file is named `<report name>_<YYYYMMDD>.zip`, using the
**generation date** — e.g. `planb_aug_20260814.zip`. Reports expire 7 days
after generation, so import within the week.

## import it into waffled

With the server running and the moengage keys in the environment:

```bash
curl -X POST http://localhost:8321/api/report-import -F "filename=planb_aug_20260814.zip"
```

The response says how many rows the report held and how many stored campaigns
got their name and channel filled in. Then reload `/audit-report`: resolved
whatsapp campaigns move from the conservative ₹0.10 default to the real
₹0.86 whatsapp rate, with their names in the findings.
