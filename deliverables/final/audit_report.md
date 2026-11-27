# Banking Help Desk: audit report

_Generated 27 Nov 2026 22:15 from this machine's audit trail, the same data as the admin **Audit log** page._

## 1. What the audit trail records

Every question asked in any portal (customer website, engineer console or admin) adds one row: when it was asked, the signed-in user (or a visitor), their role, when that user last signed in, the question and how it ended. A question handed to a support engineer shows the hand-over's current state: waiting, with which engineer, resolved by whom, or cancelled when no engineer accepted it in time.

- **Database:** `.state/memory.db` (tables `audit` and `logins`), read by the admin **Audit log** page and by this report.
- **Privacy:** questions pass through the same PII redactor as the chat before they are stored, so card numbers, phone numbers, e-mail addresses and account numbers never appear. Engineers cannot open the audit log; it is admin only.
- **Outcomes:** answered from the guides, answered from bank systems (account or transaction data, incident status), greeting, asked to clarify, declined (off-topic or unsafe), no answer in the guides, handed to an engineer, no engineer available, hand-over cancelled.

## 2. Summary

No questions have been recorded on this machine yet. Start the app (`python app.py`), sign in, ask a few questions in the customer, engineer and admin portals, and run this report again.

## 3. Outcomes

None.

## 4. By role

None.

## 5. By user

None.

## 6. Audit log

None.
