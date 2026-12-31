# ledger-sync

Loads bank movements from Gmail into the household ledger sheet
([ADR-020](../../docs/decisions/ADR-020-ledger-sync.md)). It never logs in to
the bank.

| Job | Schedule (Costa Rica) | What it does |
| --- | --- | --- |
| `notices` | Hourly, 6:20 to 22:20 | Real-time emails become rows noted `Provisional <label> …` |
| `statements` | Daily, 7:40 | Monthly PDFs confirm those rows and add the rest, noted `Est. <label> YYYY-MM` |

Both can run any number of times: a row remembers its email id in the note
(`[correo …]`), and a statement movement already in the sheet is skipped. Keep that
note when editing a row. Everything else in the row can change, but the statement
will rewrite the date, reference, description and amounts of a provisional one.

## Turn it on

1. In [Google Cloud](https://console.cloud.google.com/), create a project, enable the
   **Gmail API** and the **Google Sheets API**, and create an OAuth client of type
   **Desktop app**.
2. Set the app's audience to **In production**. While it is in *Testing*, Google
   expires the refresh token after 7 days. An app for your own account shows an
   "unverified" warning when you allow access.
3. On a laptop, from this folder, get the refresh token:

   ```bash
   pip install -r requirements.txt
   export GOOGLE_CLIENT_ID=… GOOGLE_CLIENT_SECRET=…
   PYTHONPATH=src python -m ledger_sync authorize
   ```

4. **Before merging**, store these in Vault at `secret/forge/ledger`. All of
   them must exist, or the Secret is not created. None of them belongs in git, an
   issue or a pull request.

   | Key | Value |
   | --- | --- |
   | `google_client_id`, `google_client_secret`, `google_refresh_token` | From steps 1 and 3 |
   | `sheet_id`, `ledger_tab`, `rates_tab` | The sheet, and the names of its movements and exchange rate tabs |
   | `source_label` | Name of the bank in the notes. Keep the one the sheet already uses |
   | `notice_senders`, `statement_senders` | JSON list of email addresses |
   | `notice_subjects` | JSON object, below |
   | `statement_subjects` | JSON list of subjects |
   | `account_map` | JSON object, below |

   `notice_subjects` gives the subject of each kind of notice. End it with `*` to
   accept any ending. Leave out the kinds your bank does not send.

   ```json
   {
     "purchase": "Purchase notice*",
     "payment": "Payment notice",
     "transfer": "Transfer",
     "sinpe_movil": "Mobile transfer",
     "sinpe": "Interbank transfer*"
   }
   ```

   `account_map` is JSON, from the last four digits of each account or card to its
   name in the sheet per currency. Card statements use the ending of the card
   *account*, which differs from the ending on the plastic, so list both. Use `null`
   for an account to ignore.

   ```json
   {
     "1111": {"USD": "Checking"},
     "2222": {"USD": "Card USD", "CRC": "Card CRC"},
     "3333": null
   }
   ```

5. After merging, make the new `ledger-sync` package public on GitHub if the
   first image pull fails.
6. Setting this up again? In `configmap.yaml` set `DRY_RUN: "1"` first, so nothing is
   written. Then try one job by hand and read its counts:

   ```bash
   kubectl -n ledger create job --from=cronjob/ledger-notices try-1
   kubectl -n ledger logs -f job/try-1
   ```

7. When the counts look right, set `DRY_RUN: "0"` in a pull request. To pause a job,
   add `suspend: true` to its CronJob spec.

## When a job fails

The log says which email could not be used, by id. The rest was still saved.

| Message | What to do |
| --- | --- |
| `missing from ACCOUNT_MAP` | Add that ending to `account_map` in Vault |
| `unexpected email layout`, `unknown transaction type` | Fix the parser in `notices.py`; the statement will bring the movement anyway |
| `do not add up`, `does not match its total` | Fix the parser in `statements.py`; nothing from that PDF was loaded |
| `refused the refresh token` | Repeat step 3 and update Vault |
| `ledger changed during the run` | Nothing; the next run starts over |

Emails are read for 7 days and statements for 10. After a longer outage, raise
`NOTICES_LOOKBACK_DAYS` or `STATEMENTS_LOOKBACK_DAYS` in `configmap.yaml` once.

## Develop

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Reading PDFs needs `pdftotext` (`poppler-utils`). Fixtures are invented: never commit
a real email or statement.
