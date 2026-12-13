"""Run the customer and banking services locally on separate ports, with a populated lab demo."""
import argparse
import json
import os
import secrets
import socket
import subprocess
import time
import urllib.request
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def request(url, data=None):
    raw = None if data is None else json.dumps(data).encode()
    message = urllib.request.Request(url, data=raw, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(message, timeout=10) as reply:
        return json.load(reply)


def start(stack, name, env, ready):
    logs = ROOT / "build" / "services"
    logs.mkdir(parents=True, exist_ok=True)
    stream = stack.enter_context((logs / (name + ".log")).open("w"))
    proc = subprocess.Popen([ROOT / "build/install/max-bank/bin/max-bank"], env=env, stdout=stream, stderr=stream)
    def stop():
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)
    stack.callback(stop)
    for _ in range(160):
        if proc.poll() is not None:
            raise RuntimeError(f"{name} stopped. See {stream.name}")
        try:
            if ready():
                return proc
        except OSError:
            pass
        time.sleep(.15)
    raise RuntimeError(f"{name} did not become ready. See {stream.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["deposit", "combined"])
    parser.add_argument("--port", type=int, default=8080, help="Bank port. Customer and H2 ports follow it.")
    parser.add_argument("--check", action="store_true", help="Verify both services and exit.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65533:
        parser.error("Choose a starting port from 1 to 65533")
    with ExitStack() as ports:
        for port in range(args.port, args.port+3):
            try:
                listener = ports.enter_context(socket.socket())
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", port))
                listener.listen(1)
            except OSError:
                parser.error(f"Port {port} is already in use. Choose a free range with --port.")
    subprocess.run([ROOT / "gradlew", "installDist"], cwd=ROOT, check=True)
    url = f"http://127.0.0.1:{args.port}"
    customer_url = f"http://127.0.0.1:{args.port + 1}"
    db_port = str(args.port + 2)
    env = dict(os.environ, SERVER_ADDRESS="127.0.0.1", BANK_START="2026-01-01", BANK_DATASET=args.dataset,
               SPRING_DATASOURCE_PASSWORD=secrets.token_urlsafe(24), BANK_SEED_CUSTOMERS="true")
    with ExitStack() as stack:
        customers = start(stack, "customers", dict(env, SPRING_PROFILES_ACTIVE="customer-service",
            SERVER_PORT=str(args.port+1), BANK_DB_PORT=db_port,
            SPRING_DATASOURCE_URL="jdbc:h2:mem:maxbank;DATABASE_TO_LOWER=TRUE"),
            lambda: len(request(customer_url+"/api/customers")) == 5)
        bank_env = dict(env, SPRING_PROFILES_ACTIVE="bank-service", SERVER_PORT=str(args.port),
                        BANK_CUSTOMER_URL=customer_url, SPRING_SQL_INIT_MODE="never",
                        SPRING_DATASOURCE_URL=f"jdbc:h2:tcp://127.0.0.1:{db_port}/mem:maxbank;IFEXISTS=TRUE;DATABASE_TO_LOWER=TRUE")
        bank = start(stack, "bank", bank_env, lambda: request(url+"/api/report")["journal"])
        rows = request(url+"/api/customers")
        assert rows == request(customer_url+"/api/customers")
        student = next(r["id"] for r in rows if r["surname"] == "Печерский")
        terms = {p["code"]: p for p in request(url+"/api/lookups")["products"]}
        contracts = [("D-DEMAND","DEMAND",3650), ("D-TERM","TERM",3650)]
        if args.dataset == "combined":
            contracts += [("L-ANN","ANNUITY",1200), ("L-END","BULLET",1200)]
        for ref, product, amount in contracts:
            result = request(url+"/api/contracts", dict(ref=ref, product=product, amount=amount,
                customer=student, currency="BYN", start="2026-01-01", end="2026-04-01", months=3,
                rate=terms[product]["rate"], cashNow=(product=="BULLET")))
            if product=="ANNUITY" and not args.check:
                print(f"ATM card {result['pan']}   PIN {result['pin']}", flush=True)
        report = request(url+"/api/report")
        assert len(report["accounts"]) == 2 + len(contracts)*2
        print(f"{args.dataset}: {len(rows)} customers, {len(report['accounts'])} accounts. Branch desk {url}", flush=True)
        if args.check:
            bank.terminate()
            bank.wait(timeout=15)
            start(stack, "bank-restart", bank_env, lambda: request(url+"/api/report")["journal"])
            assert request(url+"/api/report") == report
            print("Bank service restart preserved the complete ledger.")
        else:
            print("Press Ctrl+C to stop the services and discard this in-memory demo.", flush=True)
            while customers.poll() is None and bank.poll() is None:
                time.sleep(1)
            raise RuntimeError("A service exited. See build/services.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
