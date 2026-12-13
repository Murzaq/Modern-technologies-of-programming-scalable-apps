"""Run a reproducible browser defense against a private, freshly started H2 bank."""
import argparse
import base64
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from pypdf import PdfReader
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads((ROOT / "src/main/resources/demo-customers.json").read_text())
OPTIONAL = {"home", "mobile", "email", "income"}
FIELDS = {k: v for k, v in FIXTURES[0].items() if k not in OPTIONAL}
EXTRA = {k: v for k, v in FIXTURES[0].items() if k in OPTIONAL}


def api(base, path, body=None, method=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + "/api" + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read()
        return json.loads(payload, parse_float=Decimal) if payload else None


@contextmanager
def bank(dataset, out):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    address = f"http://127.0.0.1:{port}"
    env = dict(os.environ, BANK_DATASET=dataset, BANK_START="2026-01-01", BANK_SEED_CUSTOMERS="false", SERVER_PORT=str(port))
    with (out / "spring.log").open("w") as log:
        proc = subprocess.Popen([ROOT / "build/install/max-bank/bin/max-bank"], env=env, stdout=log, stderr=log)
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError(f"Bank exited. See {out / 'spring.log'}")
                try:
                    if api(address, "/report")["journal"]:
                        break
                except (OSError, KeyError):
                    pass
                time.sleep(.15)
            else:
                raise TimeoutError("Bank startup")
            yield address
        finally:
            proc.terminate()
            proc.wait(timeout=20)


class Browser:
    def __init__(self, base, out):
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1440,1080")
        options.add_argument("--lang=en")
        self.driver = webdriver.Chrome(options=options)
        self.wait = WebDriverWait(self.driver, 8, poll_frequency=.08)
        self.base, self.out = base, out
        self.driver.get(base)

    def node(self, selector):
        return self.wait.until(lambda d: d.find_element(By.CSS_SELECTOR, selector))

    def click(self, selector):
        self.node(selector).click()

    def screen(self, name):
        self.driver.save_screenshot(str(self.out / (name + ".png")))

    def fill(self, key, value):
        if key == "sex":
            self.click(f'[name=sex][value="{value}"]')
            return
        node = self.node("#" + key)
        if key in ("military", "pensioner"):
            if value:
                if not node.is_selected():
                    node.click()
            else:
                self.click(f'[data-no="{key}"]')
        elif node.tag_name == "select":
            Select(node).select_by_value(str(value))
        else:
            node.clear()
            node.send_keys(str(value))

    def customer_form(self, fields):
        self.click("#new")
        for key, value in fields.items():
            self.fill(key, value)

    def save(self):
        self.click("#customer-form button[type=submit]")

    def error(self, key):
        return self.wait.until(lambda d: d.find_element(By.ID, "error-" + key).text or False)

    def route(self, key):
        self.click(f'nav a[href="#{key}"]')

    def contract(self, product, ref, amount, customer, cash=False):
        self.click("#open-contract")
        for k, v in dict(customer=customer, product=product, ref=ref, amount=amount).items():
            self.fill(k, v)
        if cash:
            self.click("#cashNow")
        self.click("#contract-form button[type=submit]")
        self.node("#open-contract")
        if product in ("ANNUITY", "BULLET"):
            return self.node("#issued-pan").text, self.node("#issued-pin").text


def customers(b, full_test):
    b.node("#new")
    checks = []
    for row in FIXTURES:
        b.customer_form(row)
        b.save()
        b.node("#new")
    records = api(b.base, "/customers")
    assert len(records) == 5
    assert [r["surname"] for r in records] == sorted(r["surname"] for r in records)
    assert all(r["email"] is None for r in records if r["surname"] != "Печерский")
    checks.extend(["Five records entered in browser, including student", "Required-only records saved", "Sorted list"])
    if full_test:
        b.customer_form(dict(FIELDS, **EXTRA))
        b.save()
        assert "registered" in b.error("passport")
        b.fill("surname", "Другой")
        b.fill("identity_no", "9100001A123AB1")
        b.save()
        assert "registered" in b.error("passport")
        b.fill("passport", "9100001")
        b.fill("identity_no", FIELDS["identity_no"])
        b.save()
        assert "registered" in b.error("identity_no")
        checks.extend(["Exact duplicate", "Passport reused", "Personal ID reused"])
        b.fill("identity_no", "9100001A123AB1")
        for key in FIELDS:
            # Remove only this value from the actual form. Return to the unchosen
            # state for radio/checkbox controls, as in a fresh customer form.
            if key == "sex":
                b.driver.execute_script("document.querySelector('[name=sex]:checked').checked=false")
            elif key in ("pensioner", "military"):
                b.driver.execute_script("arguments[0].indeterminate=true;arguments[0].checked=false", b.node("#" + key))
            elif b.node("#" + key).tag_name == "select":
                Select(b.node("#" + key)).select_by_value("")
            else:
                b.node("#" + key).clear()
            b.save()
            assert b.error(key) == "Required field", key
            assert api(b.base, "/customers") == records
            original = {"passport": "9100001", "identity_no": "9100001A123AB1"}.get(key, FIELDS[key])
            b.fill(key, original)
            checks.append("Omitted " + key)
        bad = [("surname", "1234"), ("given", " "), ("birth", "not-a-date"), ("birth", "2015-02-31"),
               ("birth", "2015-02-29"), ("issued", "2021-02-29"), ("series", "M1"), ("passport", "12A4567"),
               ("identity_no", "bad"), ("home", "+3750"), ("mobile", "+3750"), ("email", "missing-at"), ("income", "-1")]
        for key, value in bad:
            b.fill(key, value)
            b.save()
            assert b.error(key)
            assert api(b.base, "/customers") == records
            checks.append(f"Rejected {key} = {value!r}")
            b.fill(key, dict(FIELDS, **EXTRA, passport="9100001", identity_no="9100001A123AB1")[key])
        b.click("#cancel")
        b.customer_form(dict(FIELDS, surname="Тестов", passport="9100001", identity_no="9100001A123AB1"))
        b.save()
        b.node("#new")
        temporary = next(r["id"] for r in api(b.base, "/customers") if r["passport"] == "9100001")
        b.click(f'[data-edit="{temporary}"]')
        b.fill("address", "Edited address")
        b.save()
        b.node("#new")
        assert next(r for r in api(b.base, "/customers") if r["id"] == temporary)["address"] == "Edited address"
        b.click(f'[data-delete="{temporary}"]')
        b.driver.switch_to.alert.accept()
        b.wait.until(lambda _: len(api(b.base, "/customers")) == 5)
        checks.extend(["Edit persisted", "Delete persisted"])
    b.node(".sheet").screenshot(str(b.out / "customers.png"))
    return next(r["id"] for r in records if r["surname"] == "Печерский"), checks


def reconciled(report):
    dr = sum(a["debit"] for a in report["accounts"])
    cr = sum(a["credit"] for a in report["accounts"])
    assert dr == cr == sum(j["amount"] for j in report["journal"])
    assert all(j["dr"] != j["cr"] and j["amount"] > 0 for j in report["journal"])
    return dr


def total(report, ref, event):
    return sum(j["amount"] for j in report["journal"] if j["ref"] == ref and j["event"] == event)


def atm(b, card):
    pan, pin = card
    b.route("atm")
    b.fill("pan", pan)
    b.click(".atm form button")
    b.fill("pin", pin)
    b.click(".atm form button")
    b.click("#balance")
    b.wait.until(lambda _: "1,200.00 BYN" in b.node(".receipt").text)
    b.driver.execute_script("window.print = () => window.receiptPrinted = true")
    b.click("#print")
    assert b.driver.execute_script("return window.receiptPrinted")
    b.click("#withdraw")
    for value in ("-1", "1.5", "abc"):
        b.fill("amount", value)
        b.click(".atm form button")
        assert b.error("amount")
    b.fill("amount", "75")
    b.click(".atm form button")
    b.fill("pin", pin)
    b.click(".atm form button")
    b.wait.until(lambda _: "1,125.00 BYN" in b.node(".receipt").text)
    receipt = b.node(".receipt").text
    b.node(".atm").screenshot(str(b.out / "atm-withdrawal.png"))
    rendered = b.driver.execute_cdp_cmd("Page.printToPDF", {"printBackground": True, "displayHeaderFooter": False})
    printed = b.out / "atm-receipt.pdf"
    printed.write_bytes(base64.b64decode(rendered["data"]))
    receipt_pdf = PdfReader(printed)
    assert len(receipt_pdf.pages) == 1
    paper = receipt_pdf.pages[0].extract_text()
    assert "1,125.00 BYN" in paper and "75.00 BYN" in paper and "Card services" not in paper
    result = api(b.base, "/report")
    entry = next(j for j in result["journal"] if j["event"] == "ATM_WITHDRAWAL")
    account = next(a for a in result["accounts"] if a["num"] == entry["dr"])
    assert entry["amount"] == 75 and account["available"] == 1125 and entry["ref"] == "L-ANN"
    assert entry["dr"] in receipt
    b.click("#balance")
    b.fill("pin", pin)
    b.click(".atm form button")
    b.wait.until(lambda _: "1,125.00 BYN" in b.node(".receipt").text)
    b.click("#withdraw")
    b.fill("amount", "2000")
    b.click(".atm form button")
    b.fill("pin", pin)
    b.click(".atm form button")
    b.wait.until(lambda _: "Insufficient" in b.node("#notice").text)
    assert api(b.base, "/report") == result
    b.click("#balance")
    for i in range(3):
        b.fill("pin", "0000" if pin != "0000" else "0001")
        b.click(".atm form button")
        if i < 2:
            b.wait.until(lambda _: f"remaining: {2-i}" in b.node("#notice").text)
    b.node("#pan")
    assert "three" in b.node("#notice").text
    b.fill("pan", pan)
    b.click(".atm form button")
    b.fill("pin", pin)
    b.click(".atm form button")
    b.node("#balance")
    b.click("#eject")
    b.node("#pan")
    b.route("ledger")
    b.wait.until(lambda _: "ATM_WITHDRAWAL" in b.node("#workspace").text)
    assert entry["dr"] in b.node("#workspace").text and "1,125.00" in b.node("#workspace").text
    b.screen("ledger-withdrawal")
    return dict(receipt=receipt, journal=entry, account=account)


def run(dataset, base, out):
    browser = Browser(base, out)
    try:
        initial = api(base, "/report")
        capital = 1000000 if dataset == "deposit" else 100000000000
        assert initial["journal"][0]["amount"] == capital and len(initial["accounts"]) == 2
        assert len(api(base, "/lookups")["city"]) >= 5
        student, checks = customers(browser, dataset == "deposit")
        browser.route("contracts")
        browser.contract("DEMAND", "D-DEMAND", 3650, student)
        browser.contract("TERM", "D-TERM", 3650, student)
        six = api(base, "/report")
        assert len(six["accounts"]) == 6
        reconciled(six)
        evidence = dict(dataset=dataset, opening=capital, customerChecks=checks, six=six)
        if dataset == "combined":
            card = browser.contract("ANNUITY", "L-ANN", 1200, student)
            browser.contract("BULLET", "L-END", 1200, student, cash=True)
            ten = api(base, "/report")
            assert len(ten["accounts"]) == 10
            reconciled(ten)
            evidence["ten"] = ten
            schedules = {ref: api(base, "/contracts/" + ref + "/schedule") for ref in ("L-ANN", "L-END")}
            # Independently tabulated using a monthly 1% annuity and 1.5% interest-only.
            expected = {"L-ANN": [("12", "396.03", "408.03", "803.97"), ("8.04", "399.99", "408.03", "403.98"),
                                  ("4.04", "403.98", "408.02", "0")],
                        "L-END": [("18", "0", "18", "1200"), ("18", "0", "18", "1200"), ("18", "1200", "1218", "0")]}
            for ref, rows in schedules.items():
                assert len(rows) == 3
                for row, wanted in zip(rows, expected[ref]):
                    assert tuple(row[k] for k in ("interest", "principal", "payment", "remaining")) == tuple(map(Decimal, wanted))
            browser.click('[data-schedule="L-ANN"]')
            browser.wait.until(lambda _: "408.02" in browser.node("#detail").text)
            browser.screen("repayment-schedule")
            evidence["schedules"] = schedules
            evidence["atm"] = atm(browser, card)
        else:
            browser.route("ledger")
            browser.node("#close")
            browser.screen("six-accounts")
        close_date = browser.node("#date")
        browser.driver.execute_script("arguments[0].value='2026-02-01'", close_date)
        browser.click("#close button")
        browser.wait.until(lambda _: browser.node("#clock").text == "2026-02-01")
        monthly = api(base, "/report")
        assert api(base, "/close", {"date": "2026-02-01"}) == monthly
        assert total(monthly, "D-DEMAND", "DEPOSIT_INTEREST_PAID") == Decimal("1.55")
        assert total(monthly, "D-TERM", "DEPOSIT_INTEREST_PAID") == 0
        assert total(monthly, "D-TERM", "DEPOSIT_ACCRUAL") == Decimal("20.15")
        final = api(base, "/close", {"date": "2026-04-01"})
        assert api(base, "/close", {"date": "2026-04-01"}) == final
        assert total(final, "D-DEMAND", "DEPOSIT_INTEREST_PAID") == Decimal("4.50")
        assert total(final, "D-TERM", "DEPOSIT_INTEREST_PAID") == Decimal("58.50")
        assert all(total(final, ref, "DEPOSIT_RETURN") == 3650 for ref in ("D-DEMAND", "D-TERM"))
        assert all(c["closed"] for c in api(base, "/contracts"))
        assert all(a["balance"] == 0 for a in final["accounts"] if a["code"] not in ("1010", "7327"))
        final_fund = next(a["balance"] for a in final["accounts"] if a["code"] == "7327")
        expected_fund = Decimal(capital - 63)
        if dataset == "combined":
            for ref, interest in [("L-ANN", Decimal("24.08")), ("L-END", Decimal("54"))]:
                assert total(final, ref, "LOAN_PRINCIPAL_TO_FUND") == 1200
                assert total(final, ref, "LOAN_INTEREST_PAID") == interest
                assert all(row["paid"] for row in api(base, "/contracts/" + ref + "/schedule"))
                expected_fund += interest
        assert final_fund == expected_fund
        assert next(a["balance"] for a in final["accounts"] if a["code"] == "1010") == final_fund
        evidence.update(monthly=monthly, final=final, turnover=reconciled(final))
        (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, default=str, indent=2))
        print(f"{dataset}: {len(final['accounts'])} accounts, {len(final['journal'])} postings, final cash and fund {final_fund} BYN")
    except Exception:
        browser.screen("failure")
        raise
    finally:
        browser.driver.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["deposit", "combined", "all"], default="all", nargs="?")
    args = parser.parse_args()
    subprocess.run([ROOT / "gradlew", "installDist"], cwd=ROOT, check=True)
    for dataset in (["deposit", "combined"] if args.dataset == "all" else [args.dataset]):
        out = ROOT / "build" / "defense" / dataset
        out.mkdir(parents=True, exist_ok=True)
        with bank(dataset, out) as base:
            run(dataset, base, out)
