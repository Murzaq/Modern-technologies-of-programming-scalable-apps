# Max Bank

A local Java 21 / Spring banking lab with a browser client and H2. Variant **6** uses Беларусбанк as the reference institution. Печерский Максим Дмитриевич is the demo customer who holds both deposits and both loans. Identity documents, dates and contact details are fictional.

## Start the application

Install JDK 21. Run the following commands from the repository root. Gradle Wrapper downloads the build dependencies on the first run.

```sh
./gradlew run
```

Open [the branch desk](http://127.0.0.1:8080). This starts the integrated application with five customers, the reference tables, an opening cash/fund entry and no contracts. A new process starts with fresh H2 data. The initial banking date is 1 January 2026.

```sh
BANK_DATASET=deposit ./gradlew run
BANK_DATASET=combined ./gradlew run
```

Run one of the two commands at a time. The deposit dataset starts with BYN 1 million. The combined dataset starts with BYN 100 billion. For an empty customer list, set `BANK_SEED_CUSTOMERS=false`. To change the initial banking date, set `BANK_START=YYYY-MM-DD`.

## Reproduce the live demos

The following launchers require Python 3.10+ and JDK 21. Each starts a customer REST service, a banking REST service and the branch desk. They open contracts through the API. Press Ctrl+C to stop the demo.

| Lab | Command | What to inspect |
|---|---|---|
| 1 · Customers | `BANK_SEED_CUSTOMERS=false ./gradlew run` | Add a customer, repeat the passport, edit the address and check surname order. |
| 2 · Deposits | `python3 scripts/services.py deposit` | Open Ledger. Six accounts are present. Close through 2026-02-01 for the first monthly payout, then 2026-04-01 for maturity. |
| 3 · Loans | `python3 scripts/services.py combined` | Open Contracts and choose Schedule for L-ANN and L-END. Ledger contains ten accounts before closing. |
| 4 · ATM | `python3 scripts/services.py combined` | Before closing through maturity, open ATM. Enter the card number and PIN printed in the terminal. Inquire, withdraw 75 BYN, and inquire again. Open Ledger to find ATM_WITHDRAWAL. |

The branch desk uses port 8080, the customer service 8081 and loopback H2 TCP 8082. Pass `--port 8180` to move all three. The bank forwards customer API calls to the customer service. Both services use the same in-memory database so a customer with a contract cannot be deleted. Restarting the banking service retains the journal while the customer service holds H2 open.

## Run the checks and rebuild the reports

The browser defense uses Chrome, Selenium WebDriver and Python 3.12. Selenium Manager obtains a matching ChromeDriver on the first run. The report builder uses Arial, Georgia and Courier New on macOS, or DejaVu fonts on Linux.

```sh
./gradlew clean test
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements.txt
.venv/bin/python scripts/defense.py deposit
.venv/bin/python scripts/defense.py combined
.venv/bin/python scripts/reports.py
```

Each defense starts its own H2 instance on a free loopback port and stops it on exit. The deposit defense enters all five customers through WebDriver and exercises the Lab 1 rejection cases. The combined defense signs all four contracts in the browser, checks both full loan schedules against independent values, prints the ATM receipt and compares it with the matching journal entry. Both defenses close through maturity and retry the same dates. Results, screenshots and opening/monthly/final ledgers are written to `build/defense/<dataset>/`.

The Gradle tests exercise the REST API and compare H2 rows before and after each rejected customer write. They also check concurrent day closing, early redemption, account checksums, month-end dates and final-payment rounding. To check the separate services and verify the journal after stopping and restarting the banking process:

```sh
python3 scripts/services.py deposit --port 8180 --check
python3 scripts/services.py combined --port 8180 --check
```

## Verified examples

| Observation | Result |
|---|---:|
| Demand deposit interest paid on 1 February, on BYN 3,650 at 0.50% | BYN 1.55 |
| Demand / fixed-term interest over 90 days | BYN 4.50 / 58.50 |
| Deposit demo final cash and fund, each | BYN 999,937.00 |
| Annuity payments on BYN 1,200 at 12% | BYN 408.03, 408.03, 408.02 |
| Interest-only loan payments on BYN 1,200 at 18% | BYN 18.00, 18.00, 1,218.00 |
| ATM available on L-ANN before / after the BYN 75 withdrawal | BYN 1,200.00 / 1,125.00 |
| Combined demo final cash and fund, each | BYN 100,000,000,015.08 |

## Reading the ledger

Each row of `journal` stores a debit account, a credit account and one positive decimal amount. Account turnover is the sum of those rows. The deposit opening transfers the cash received to the development fund through the customer's principal account. Daily interest moves out of the fund and into the interest account. The deposit form supports early cash redemption of a demand deposit.

The simplified diagrams in the assignments contain one-sided cash movements. To reconcile each operation, the application records cash against its counterpart. On loan allocation it debits the fund and credits the customer's 2400 account. The balance report shows both its signed active-account book balance (debit minus credit) and the credit available to withdraw (credit minus debit). A withdrawal debits **that same 2400 account** and credits cash. The repayment schedule tracks outstanding debt independently. Signing with immediate disbursement pays all proceeds through cash. With ATM collection, any uncollected proceeds are disbursed at maturity before the final repayment. The labs assume timely payment.

Account numbers are four chart digits, an eight-digit sequence and a check digit. The first twelve digits have alternating weights 1 and 3. The last digit makes the weighted sum a multiple of ten. Both the single funding amount for the selected dataset and all later transfers are journal entries.