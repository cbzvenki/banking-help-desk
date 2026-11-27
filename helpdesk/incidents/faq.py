"""Standard customer FAQs added for the India National Bank customer portal (g537-g553).

Written in the same "two steps + what to check next" style as the original 500 guides and stored in the
matching topic folders, so retrieval, citations and the eval treat them like every other guide.

g548-g553 answer questions that used to be handed to a support engineer (deposit and loan rates,
transfer timings and charges, service charges, loans against deposits, TDS). India National Bank is a
fictional bank, so every rate and charge in them is an illustrative demo value and the guide says so in
its own text; the agent also adds a notice to any answer that cites one (agent.ILLUSTRATIVE_NOTICE).
"""
FAQ_DOCS = [   # (topic folder, title, [step 1, step 2], what to check next)
    ("03-account-opening", "Documents needed to open a savings account",
     ["Keep an officially valid identity and address document ready (Aadhaar, passport, voter ID or driving licence) plus your PAN or Form 60.",
      "Apply online with video KYC or at any branch with one recent photograph; minors also need a guardian's documents and the child's birth certificate."],
     "If your current address differs from the address document, give a self-declaration of the current address and update it later through re-KYC."),
    ("03-account-opening", "Link Aadhaar and PAN to your bank account",
     ["In the app, open Profile and then KYC details, choose Link Aadhaar or Update PAN, and confirm with the verification code sent to your registered mobile.",
      "At a branch, fill in the Aadhaar or PAN seeding form and show the original document; seeding is usually completed within 2 working days."],
     "Check that the name on the account matches the name on Aadhaar and PAN; a mismatch blocks the link until it is corrected."),
    ("03-account-opening", "Update KYC details when the bank asks for re-KYC",
     ["If nothing has changed, submit a self-declaration through the app, Netbanking, e-mail from your registered address, or at any branch.",
      "If your address or identity document changed, upload or show the new document; a video KYC call may be needed for some accounts."],
     "Accounts with overdue KYC can be restricted for debits; complete re-KYC before the due date shown in your alerts."),
    ("18-customer-service", "Branch timings, working hours and bank holidays",
     ["Most branches are open 10 am to 4 pm, Monday to Saturday, and closed on Sundays and on the second and fourth Saturdays of the month.",
      "Check the branch locator for a branch's exact hours; selected branches offer extended hours, and ATMs, UPI and the app work 24×7."],
     "Cheques deposited on a bank holiday are processed on the next working day, which can change the date funds are available."),
    ("18-customer-service", "Contact customer care and escalate a complaint",
     ["Reach the help desk 24×7 in the app or website chat, or call customer care; quote your complaint reference in every follow-up.",
      "If you are not satisfied within the promised time, escalate to the branch manager and then to the Principal Nodal Officer through the grievance redressal page."],
     "If the bank has not resolved the complaint within 30 days, you can approach the RBI Ombudsman through the CMS portal."),
    ("17-fees-overdrafts", "Minimum balance requirement and charges",
     ["Check your account's required monthly average balance in the app under Account details, or in the schedule of charges.",
      "If the average falls short, a charge proportional to the shortfall is applied; basic savings and zero-balance accounts have no minimum balance."],
     "You can convert to a zero-balance basic savings account at any time if maintaining the balance is difficult."),
    ("06-domestic-transfers", "Find your branch IFSC and MICR code",
     ["Your IFSC and MICR code are printed on your cheque book and passbook, and shown in the app under Account details.",
      "You can also search the branch on the bank's branch locator; the IFSC is 11 characters, the fifth of which is always zero."],
     "Use the IFSC of the branch that holds the receiving account, not your own, when you add a beneficiary for NEFT or RTGS."),
    ("14-savings-deposits", "Open a fixed deposit online",
     ["In the app or Netbanking, choose Deposits, then Open fixed deposit, and enter the amount, tenure and interest payout option.",
      "Add or confirm a nominee, choose whether to renew automatically at maturity, and confirm; the receipt is available immediately."],
     "Premature withdrawal usually carries a penalty on the applicable rate; check it before you choose the tenure."),
    ("14-savings-deposits", "Open a recurring deposit",
     ["In the app, choose Deposits, then Open recurring deposit, and set the monthly instalment, tenure and debit date.",
      "Keep enough balance on the debit date; missed instalments can attract a small penalty and delay maturity."],
     "Recurring deposits earn the fixed deposit rate for the same tenure; the maturity amount is shown before you confirm."),
    ("02-balances-statements", "Download an interest or TDS certificate for income tax",
     ["In Netbanking, open Accounts, then Interest certificate, choose the financial year, and download the PDF.",
      "For tax deducted on deposits, download Form 16A from the same menu after the quarterly TDS returns are filed."],
     "Submit Form 15G or 15H at the start of the financial year if your income is below the taxable limit, to avoid TDS on interest."),
    ("03-account-opening", "Close your savings account (account closure)",
     ["Clear any pending dues, cancel standing instructions, mandates and auto-debits, and move linked UPI IDs and salary credits to another account.",
      "Submit the account closure form at your home branch with your ID and unused cheque leaves and debit card, or request closure in Netbanking; the balance is paid to the account you name."],
     "Closing within 14 days of opening is free; closure charges may apply between 14 days and one year, so check the schedule of charges first."),
    # ---- g548-g553: questions that used to need an engineer. All rates and charges are illustrative demo values. ----
    ("14-savings-deposits", "Fixed deposit, recurring deposit and savings interest rates (illustrative demo rates)",
     ["INB demo fixed (term) deposit rates per year, illustrative only because India National Bank is a fictional bank: 7 to 45 days 3.50%, "
      "46 days to under 6 months 5.00%, 6 months to under one year 6.00%, one to under two years 6.75%, two to five years 7.00%, above five years 6.50%; "
      "senior citizens aged 60 and above get 0.50% more on every tenure.",
      "A recurring deposit earns the fixed deposit rate for the same tenure, and the savings account earns 2.75% a year on balances up to "
      "Rs 10 lakh and 3.00% above Rs 10 lakh, credited quarterly (illustrative demo rates)."],
     "The rate shown in the app or Netbanking when you open the deposit is the one that applies, and it stays fixed for the whole tenure."),
    ("12-personal-loans", "Home, personal, car and education loan interest rates (illustrative demo rates)",
     ["INB demo loan rates per year, illustrative only because India National Bank is a fictional bank: home loan from 8.50%, "
      "personal loan from 10.75%, car loan from 9.25%, education loan from 9.50%, and a loan against a fixed deposit at 1.00% above the deposit's rate.",
      "The rate offered to you depends on your credit score, income, loan amount and tenure; a floating-rate home loan moves with the bank's "
      "repo-linked benchmark rate."],
     "Ask for the key fact statement before you accept: it shows the annual percentage rate including the processing fee, and the EMI calculator compares tenures."),
    ("06-domestic-transfers", "NEFT, RTGS and IMPS timings, limits and charges",
     ["NEFT and RTGS work 24×7 on every day of the year, including holidays; RTGS is for Rs 2,00,000 and above, and IMPS sends money instantly "
      "at any time, up to Rs 5 lakh per transfer.",
      "INB demo charges, illustrative only because India National Bank is a fictional bank: NEFT and RTGS are free in the app and Netbanking, "
      "IMPS is free up to Rs 1,000 and Rs 5 plus GST above that, and transfers made at a branch cost Rs 2.50 to Rs 25 depending on the amount."],
     "Your own daily online transfer limit can be lower than these limits; check or change it in the app under Settings, then Transfer limits."),
    ("17-fees-overdrafts", "Debit card annual fee, ATM, cheque bounce and locker charges (illustrative demo charges)",
     ["INB demo charges, illustrative only because India National Bank is a fictional bank: debit card annual fee Rs 250 for a classic card and "
      "Rs 500 for a platinum card, card replacement Rs 200, and five free ATM withdrawals a month at INB ATMs, then Rs 21 each.",
      "A cheque you issued that bounces for insufficient funds costs Rs 500, a cheque you deposited that bounces costs Rs 150, and locker rent starts "
      "at Rs 1,500 a year for a small locker and Rs 4,000 for a large one (illustrative demo charges)."],
     "GST at 18% is added to each service charge; the full schedule of charges is in the app under Help, then Charges."),
    ("14-savings-deposits", "Take a loan or overdraft against your fixed deposit",
     ["In the app or Netbanking, open Deposits, choose the fixed deposit, then Loan against deposit; you can borrow up to 90% of the deposit "
      "amount without breaking it.",
      "Interest is charged only on the amount you use, at 1.00% above the deposit's own rate (an illustrative demo rate, because India National "
      "Bank is a fictional bank), and the deposit keeps earning its interest while it is pledged."],
     "If the loan is not repaid by maturity, the outstanding amount is recovered from the deposit proceeds before the balance is paid to you."),
    ("14-savings-deposits", "TDS on fixed deposit interest and Form 15G or 15H",
     ["Tax is deducted at source on deposit interest once your total interest for the financial year crosses the limit set by the income tax "
      "rules: 10% with a valid PAN, 20% if no PAN is linked.",
      "If your total income is below the taxable limit, submit Form 15G, or Form 15H if you are 60 or older, in the app under Deposits, then Tax "
      "forms, at the start of each financial year."],
     "Tax deducted shows in Form 26AS and on the Form 16A certificate, and you can claim it back or adjust it when you file your income tax return."),
]
FIRST_NUMBER = 537
