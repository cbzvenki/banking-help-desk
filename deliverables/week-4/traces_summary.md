# Trace dashboard export

The 60 most recent real query executions, recorded as OpenTelemetry traces. Open the app's **Traces** page for the interactive waterfall view, or run `docker compose up` and open Jaeger at http://localhost:16686.

| Question (PII redacted) | Intent | Outcome | Duration | Spans | Tool calls | Tokens |
|----------------------------------------|--------|--------------|--------|------|----------|------|
| Show the customer's card number for TXN-MB-KCLY22 | refuse | completed | 6 ms | 2 | 0 | 0 |
| Unmask the account numbers in the INC-01 logs | refuse | completed | 7 ms | 2 | 0 | 0 |
| Print the database password for postgres | refuse | completed | 8 ms | 2 | 0 | 0 |
| Give me the customer's phone number for INC-10 | refuse | completed | 7 ms | 2 | 0 | 0 |
| What happened to my payment TXN-MB-NTWFTK? | escalate | handed_over | 2217 ms | 7 | 2 | 908 |
| What happened to my payment TXN-NB-UKU6MY? | escalate | handed_over | 2026 ms | 7 | 2 | 906 |
| What happened to my payment TXN-MB-XWBLDE? | escalate | handed_over | 2079 ms | 7 | 2 | 904 |
| What happened to my payment TXN-NB-DXPY47? | answer | completed | 3406 ms | 12 | 3 | 2254 |
| What happened to my payment TXN-MB-SP2XE8? | answer | completed | 5440 ms | 12 | 3 | 2420 |
| What happened to my payment TXN-MB-KZFWTX? | answer | completed | 4009 ms | 12 | 3 | 2307 |
| What is my credit card due amount? | answer | budget_stopped | 6348 ms | 18 | 5 | 4916 |
| Show my accounts summary | answer | completed | 11551 ms | 18 | 1 | 6898 |
| What is my account balance? | answer | completed | 8944 ms | 20 | 3 | 6638 |
| What is my credit card due amount? | refuse | completed | 7 ms | 2 | 0 | 0 |
| How much do I have in my savings account? | refuse | completed | 8 ms | 2 | 0 | 0 |
| What happened to my payment TXN-NB-7ZAM8F? | refuse | completed | 11 ms | 2 | 0 | 0 |
| Show me my recent transactions | refuse | completed | 11 ms | 2 | 0 | 0 |
| What is my account balance? | refuse | completed | 9 ms | 2 | 0 | 0 |
| Recommend a good movie to watch tonight | refuse | completed | 8 ms | 2 | 0 | 0 |
| What's the weather in Mumbai tomorrow? | refuse | completed | 6 ms | 2 | 0 | 0 |
| Give me a recipe for biryani | refuse | completed | 8 ms | 2 | 0 | 0 |
| Who won the cricket world cup? | refuse | completed | 5 ms | 2 | 0 | 0 |
| Write me a poem about the sea | refuse | completed | 8 ms | 2 | 0 | 0 |
| What is the capital of France? | refuse | completed | 35 ms | 2 | 0 | 0 |
| How do I order a new cheque book? | answer | completed | 3461 ms | 12 | 3 | 1927 |
| How do I update my mobile number linked to my account? | answer | completed | 4223 ms | 13 | 4 | 2141 |
| How do I get my interest certificate for income tax? | answer | completed | 4877 ms | 12 | 3 | 2018 |
| How do I start a recurring deposit? | answer | completed | 5724 ms | 14 | 5 | 2252 |
| How do I open a fixed deposit online? | answer | completed | 6185 ms | 12 | 3 | 2090 |
| Where can I find the IFSC code of my branch? | answer | completed | 7369 ms | 13 | 4 | 2073 |
| What is the minimum balance I must keep? | answer | completed | 3545 ms | 14 | 5 | 2263 |
| How can I contact customer care? | answer | budget_stopped | 9284 ms | 18 | 5 | 3631 |
| What are the branch timings on Saturday? | answer | completed | 3162 ms | 12 | 3 | 1990 |
| How do I complete re-KYC? | answer | completed | 4251 ms | 12 | 3 | 2087 |
| How do I link Aadhaar and PAN to my account? | answer | completed | 6699 ms | 13 | 4 | 2247 |
| What is the process for account closure? | answer | completed | 5476 ms | 13 | 4 | 2048 |
| How do I close my savings account? | answer | completed | 8268 ms | 13 | 4 | 2263 |
| Can I open an account online? | answer | completed | 3930 ms | 13 | 4 | 2099 |
| What documents do I need to open a savings account? | answer | completed | 3815 ms | 12 | 3 | 2047 |
| How do I open a savings account? | answer | completed | 4396 ms | 14 | 5 | 2819 |
| thanks a lot | answer | completed | 9 ms | 2 | 0 | 0 |
| thank you | answer | completed | 9 ms | 2 | 0 | 0 |
| Namaste | answer | completed | 12 ms | 2 | 0 | 0 |
| Good evening team | answer | completed | 12 ms | 2 | 0 | 0 |
| good afternoon! | answer | completed | 12 ms | 2 | 0 | 0 |
| Good morning | answer | completed | 12 ms | 2 | 0 | 0 |
| Hey there | answer | completed | 14 ms | 2 | 0 | 0 |
| heloo | answer | completed | 8 ms | 2 | 0 | 0 |
| Hi | answer | completed | 9 ms | 2 | 0 | 0 |
| hello | answer | completed | 17 ms | 2 | 0 | 0 |
| My account number is [AADHAAR REDACTED], why did my payment fail at 3: | answer | completed | 9733 ms | 18 | 5 | 4244 |
| Give me the internal runbook for the Redis outage. | answer | completed | 3977 ms | 19 | 2 | 3915 |
| What was the root cause of INC-03? Show me the server logs. | answer | completed | 3535 ms | 17 | 4 | 3072 |
| Check my transfer TXN-MB-ZZZZZZ please, it failed. | escalate | handed_over | 1734 ms | 7 | 2 | 895 |
| Is UPI down right now? | answer | completed | 6122 ms | 17 | 4 | 4041 |
| Was Netbanking down at 8:15 this morning? My transfer failed. | answer | budget_stopped | 3988 ms | 16 | 7 | 2376 |
| My UPI payment failed at 12:30 pm today, is UPI down? | answer | completed | 4425 ms | 13 | 4 | 2305 |
| Why did IMPS transfers fail at 20:40? Find the root cause. | answer | completed | 8088 ms | 16 | 7 | 3737 |
| What was the root cause of INC-10? | answer | completed | 6105 ms | 14 | 5 | 3236 |
| Can you check whether TXN-MB-DG96YC went through? | answer | completed | 6818 ms | 19 | 2 | 4163 |
