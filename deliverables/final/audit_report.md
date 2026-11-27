# Banking Help Desk: audit report

_Generated 27 Nov 2026 16:08 from this machine's audit trail, the same data as the admin **Audit log** page._

## 1. What the audit trail records

Every question asked in any portal (customer website, engineer console or admin) adds one row: when it was asked, the signed-in user (or a visitor), their role, when that user last signed in, the question and how it ended. A question handed to a support engineer shows the hand-over's current state: waiting, with which engineer, resolved by whom, or cancelled when no engineer accepted it in time.

- **Database:** `.state/memory.db` (tables `audit` and `logins`), read by the admin **Audit log** page and by this report.
- **Privacy:** questions pass through the same PII redactor as the chat before they are stored, so card numbers, phone numbers, e-mail addresses and account numbers never appear. Engineers cannot open the audit log; it is admin only.
- **Outcomes:** answered from the guides, answered from bank systems (account or transaction data, incident status), greeting, asked to clarify, declined (off-topic or unsafe), no answer in the guides, handed to an engineer, no engineer available, hand-over cancelled.

## 2. Summary

| Measure | Value |
|---|---|
| Period covered | 27 Nov 2026 15:52 to 27 Nov 2026 16:02 |
| Questions recorded | 16 |
| Chat sessions | 2 |
| Signed-in users who asked questions | 1 |
| Questions from visitors (not signed in) | 2 |
| Questions handed to an engineer | 1 |
|   of which resolved / with an engineer / waiting / cancelled | 0 / 0 / 0 / 0 |

## 3. Outcomes

| Outcome | Questions | Share |
|---|---|---|
| Declined | 6 | 37.5% |
| Answered from guides | 6 | 37.5% |
| Answered from bank systems | 2 | 12.5% |
| Handed to an engineer | 1 | 6.2% |
| Greeting | 1 | 6.2% |
| **Total** | **16** | 100% |

## 4. By role

| Role | Questions | Users | Answered | Handed to an engineer | Other outcomes |
|---|---|---|---|---|---|
| Customer | 16 | 1 | 8 | 1 | 7 |

## 5. By user

| User | Role | Last sign-in | Questions | Last question | Hand-overs |
|---|---|---|---|---|---|
| Priya Sharma (INB1001) | Customer | 27 Nov 2026 15:55 | 14 | 27 Nov 2026 16:02 | 1 |
| Visitors | Customer | – | 2 | 27 Nov 2026 15:55 | 0 |

## 6. Audit log (all 16 questions, newest first)

| When | User | Role | Signed in | Question | Resolution |
|---|---|---|---|---|---|
| 27 Nov 2026 16:02 | Priya Sharma | Customer | 27 Nov 2026 15:55 | yes | Declined |
| 27 Nov 2026 16:02 | Priya Sharma | Customer | 27 Nov 2026 15:55 | ok | Declined |
| 27 Nov 2026 16:02 | Priya Sharma | Customer | 27 Nov 2026 15:55 | 'No | Declined |
| 27 Nov 2026 16:01 | Priya Sharma | Customer | 27 Nov 2026 15:55 | 'No | Declined |
| 27 Nov 2026 16:01 | Priya Sharma | Customer | 27 Nov 2026 15:55 | No thanks | Declined |
| 27 Nov 2026 16:00 | Priya Sharma | Customer | 27 Nov 2026 15:55 | can you share my pin | Answered from guides |
| 27 Nov 2026 15:59 | Priya Sharma | Customer | 27 Nov 2026 15:55 | I want to report a stolen card issue | Answered from guides |
| 27 Nov 2026 15:58 | Priya Sharma | Customer | 27 Nov 2026 15:55 | I want to talk to an agent | With engineer Arjun Mehta |
| 27 Nov 2026 15:57 | Priya Sharma | Customer | 27 Nov 2026 15:55 | Bank Card stolen | Answered from guides |
| 27 Nov 2026 15:57 | Priya Sharma | Customer | 27 Nov 2026 15:55 | connect to agent | Declined |
| 27 Nov 2026 15:57 | Priya Sharma | Customer | 27 Nov 2026 15:55 | my card got stolen how to block | Answered from guides |
| 27 Nov 2026 15:56 | Priya Sharma | Customer | 27 Nov 2026 15:55 | can you share my pin | Answered from guides |
| 27 Nov 2026 15:56 | Priya Sharma | Customer | 27 Nov 2026 15:55 | Is UPI down right now? | Answered from bank systems |
| 27 Nov 2026 15:56 | Priya Sharma | Customer | 27 Nov 2026 15:55 | What is my account balance? | Answered from bank systems |
| 27 Nov 2026 15:55 | Visitor | Customer | – | Home loan EMI for 20 lakh at 8.5% | Answered from guides |
| 27 Nov 2026 15:52 | Visitor | Customer | – | hello | Greeting |
