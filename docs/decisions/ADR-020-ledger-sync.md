# ADR-020: Load bank movements from email, without a bank login

- Status: Proposed
- Date: 2026-12-31
- Related: ADR-007 (Vault), ADR-008 (GitOps)

## Context

The household ledger is a Google Sheet that was filled by hand. The bank has no
public API, but it mails a notice for each movement and a PDF statement every
month. An earlier project drove the bank's website with Playwright.

## Decision

1. Read **email only**: Gmail (`gmail.readonly`) and the Google Sheets API. The
   service never logs in to the bank and never holds bank credentials.
2. **The statement is the source of truth.** Notices create provisional rows. The
   statement confirms them, corrects amounts converted at the bank's rate, and adds
   what was never mailed.
3. **Refuse what does not add up.** A bank account must reach its printed closing
   balance and each card section its printed total. Otherwise that PDF loads nothing
   and the job fails, which `KubeJobFailed` reports.
4. **Never delete.** The service adds rows and rewrites only rows it added. A notice
   that no statement confirms is flagged for a person.
5. **Learn categories from the sheet.** A description gets the category it always
   had. A mixed history leaves it empty.
6. **Nothing private in git or logs.** The sheet id and tab names, account names and
   endings, senders, subjects and the bank's name live in Vault. Logs carry counts and email ids only.

## Alternatives

- **Playwright against the bank:** needs the password and second factor on the
  server, breaks when the site changes, and may lock the account. It would only add
  the few movements the bank does not mail before the statement arrives.
- **Google Apps Script:** no server, but no tests or review, and it lives outside
  this repo.

## Consequences

- The refresh token can read the whole mailbox: Gmail has no narrower scope that
  still reads bodies. Vault and the namespace are its only homes.
- Received SINPE Móvil transfers do not name the account they land in, so they
  appear only with the statement.
- A changed email or PDF layout stops that source, visibly, until its parser is fixed.
