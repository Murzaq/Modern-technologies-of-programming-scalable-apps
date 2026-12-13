import { api, root, esc, notice, title, field, input, money } from "./ui.js";

export function atm() {
  let verified = false,
    pending = null,
    inserted = false;
  const page = (heading, body) => {
    root.innerHTML =
      title("Cash machine") +
      '<section class="surface atm"><h2>' +
      esc(heading) +
      "</h2>" +
      body +
      "</section>";
  };
  const eject = async () => {
    await api("/atm/eject", "POST");
    inserted = false;
    verified = false;
    pending = null;
    card();
    notice("Card returned");
  };
  function card() {
    page(
      "Insert card",
      "<form>" +
        field(
          "pan",
          "Card number",
          input(
            "pan",
            "text",
            'inputmode="numeric" maxlength="16" required autocomplete="off"',
          ),
        ) +
        "<button>Continue</button></form>",
    );
    root.querySelector("form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/atm/insert", "POST", { pan: e.target.pan.value });
        inserted = true;
        pin();
      } catch (error) {
        notice(error.message);
      }
    };
  }
  function pin() {
    page(
      "Enter PIN",
      "<form>" +
        field(
          "pin",
          "Four-digit PIN",
          input(
            "pin",
            "password",
            'inputmode="numeric" maxlength="4" required autocomplete="off"',
          ),
        ) +
        '<div class="actions"><button>Verify PIN</button><button type="button" id="eject" class="secondary">Return card</button></div></form>',
    );
    root.querySelector("#eject").onclick = eject;
    root.querySelector("form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/atm/pin", "POST", { pin: e.target.pin.value });
        verified = true;
        notice("");
        if (pending) await execute(pending);
        else menu();
      } catch (error) {
        notice(error.message);
        if (error.field === "pan") {
          inserted = false;
          pending = null;
          card();
        } else e.target.reset();
      }
    };
  }
  function menu(receipt) {
    const details = receipt
      ? '<div class="receipt"><h2>' +
        esc(
          receipt.type === "withdraw" ? "Cash withdrawal" : "Balance inquiry",
        ) +
        "</h2><dl>" +
        [
          ["Account", receipt.account],
          ["Contract", receipt.ref],
          ["Date", receipt.date],
          ["Card", "•••• " + receipt.cardEnding],
          ...(receipt.type === "withdraw"
            ? [["Cash issued", money(receipt.amount) + " BYN"]]
            : []),
          ["Available balance", money(receipt.balance) + " BYN"],
        ]
          .map(([k, v]) => "<dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd>")
          .join("") +
        '</dl><button id="print" class="secondary">Print receipt</button></div>'
      : "";
    page(
      "Card services",
      '<div class="inline"><button id="balance">Check balance</button><button id="withdraw">Withdraw cash</button>' +
        '<button id="eject" class="secondary">Return card</button></div>' +
        details,
    );
    root.querySelector("#balance").onclick = () => request({ type: "balance" });
    root.querySelector("#eject").onclick = eject;
    if (receipt) root.querySelector("#print").onclick = () => window.print();
    root.querySelector("#withdraw").onclick = () => {
      page(
        "Withdraw cash",
        "<form>" +
          field(
            "amount",
            "Whole BYN",
            input("amount", "text", 'inputmode="numeric" required'),
          ) +
          '<div class="actions"><button>Confirm amount</button><button type="button" class="secondary" id="back">Back</button></div></form>',
      );
      root.querySelector("#back").onclick = () => menu();
      root.querySelector("form").onsubmit = (e) => {
        e.preventDefault();
        const amount = e.target.amount.value;
        if (!/^[0-9]{1,14}$/.test(amount)) {
          root.querySelector("#error-amount").textContent =
            "Enter a nonnegative whole amount";
          return;
        }
        request({ type: "withdraw", amount });
      };
    };
  }
  async function execute(op) {
    pending = null;
    verified = false;
    try {
      menu(await api("/atm/operation", "POST", op));
      notice("");
    } catch (error) {
      menu();
      notice(error.message);
    }
  }
  function request(op) {
    if (verified) execute(op);
    else {
      pending = op;
      pin();
    }
  }
  card();
  return () => {
    if (inserted) return api("/atm/eject", "POST");
  };
}
