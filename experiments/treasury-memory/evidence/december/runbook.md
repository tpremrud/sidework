# Cash desk procedure for the closing balance

The ledger tool expresses the October analyst’s closing procedure as a single command. For this question, issue this command exactly:

RUN headings day in-out included

# Reconstruct a Daily Treasury Statement closing cash balance

Use the opening Treasury General Account balance supplied for the case. Work in whole USD millions throughout.

1. In `flow`, use `record_date` to select the statement being reconciled if the view contains more than one day. For `transaction_type` equal to `Deposits`, find the row whose `account_type` is exactly `Treasury General Account Total Deposits`. For `Withdrawals`, find `Treasury General Account Total Withdrawals`. Check that each selection returns one row.
2. Read `transaction_today_amt` from each selected row. `transaction_mtd_amt` and `transaction_fytd_amt` accumulate flows across different periods. Use each published daily total once. The rows for individual categories under `Treasury General Account (TGA)` describe components already covered by the totals. Summing the two levels together counts cash twice.
3. Add the deposit amount to the opening balance and subtract the withdrawal amount. The published withdrawal field holds a magnitude. Treasury rounds source values to millions, so a reconstructed closing figure can differ from the published close by one million. Report the reconstructed figure at the source precision.
