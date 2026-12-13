import {
  api,
  root,
  esc,
  notice,
  title,
  table,
  field,
  input,
  select,
  errors,
  group,
  values,
  money,
} from "./ui.js";

function anniversary(date, months) {
  if (!date || !Number.isInteger(months) || months < 1 || months > 120)
    return "";
  const anchor = new Date(date + "T00:00:00Z");
  if (isNaN(anchor)) return "";
  const day = anchor.getUTCDate();
  anchor.setUTCDate(1);
  anchor.setUTCMonth(anchor.getUTCMonth() + months);
  const last = new Date(
    Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth() + 1, 0),
  ).getUTCDate();
  anchor.setUTCDate(Math.min(day, last));
  return anchor.toISOString().slice(0, 10);
}

export async function contracts(lookups) {
  const [list, customers] = await Promise.all([
    api("/contracts"),
    api("/customers"),
  ]);
  root.innerHTML =
    title("Contracts", '<button id="open-contract">Open contract</button>') +
    table(
      [
        "Number",
        "Customer",
        "Product",
        "Principal (BYN)",
        "Maturity",
        "Status",
        "Details",
      ],
      list.map((c) => {
        const owner = customers.find((person) => person.id === c.customer_id);
        const deposit = ["DEMAND", "TERM"].includes(c.product);
        const action = deposit
          ? c.product === "DEMAND" && !c.closed
            ? '<button data-redeem="' + esc(c.ref) + '">Redeem</button>'
            : ""
          : '<button data-schedule="' + esc(c.ref) + '">Schedule</button>';
        return [
          esc(c.ref),
          esc(owner.surname + " " + owner.given),
          esc(c.product),
          money(c.amount),
          esc(c.end_date),
          c.closed ? "Closed" : "Active",
          action,
        ];
      }),
      "No contracts. Open a contract for an existing customer.",
    ) +
    '<section id="detail"></section>';
  root.querySelector("#open-contract").onclick = () =>
    contractForm(lookups, customers);
  root.querySelectorAll("[data-schedule]").forEach(
    (button) =>
      (button.onclick = async () => {
        const rows = await api(
          "/contracts/" + button.dataset.schedule + "/schedule",
        );
        root.querySelector("#detail").innerHTML =
          "<h2>Repayment schedule · " +
          esc(button.dataset.schedule) +
          "</h2>" +
          table(
            [
              "Due",
              "Opening debt",
              "Interest",
              "Principal",
              "Payment",
              "Remaining",
              "Status",
            ],
            rows.map((r) => [
              esc(r.due),
              ...[
                "opening",
                "interest",
                "principal",
                "payment",
                "remaining",
              ].map((k) => money(r[k])),
              r.paid ? "Paid" : "Scheduled",
            ]),
          );
      }),
  );
  root.querySelectorAll("[data-redeem]").forEach(
    (button) =>
      (button.onclick = async () => {
        if (!confirm("Return this demand deposit and settle its interest?"))
          return;
        try {
          await api("/contracts/" + button.dataset.redeem + "/redeem", "POST");
          await contracts(lookups);
          notice("Deposit returned");
        } catch (e) {
          notice(e.message);
        }
      }),
  );
}

async function contractForm(lookups, customers) {
  const day = (await api("/report")).date;
  root.innerHTML =
    title("Open contract") +
    '<form id="contract-form">' +
    group(
      "Customer and product",
      field(
        "customer",
        "Customer",
        select(
          "customer",
          customers.map((c) => [
            c.id,
            [c.surname, c.given, c.patronymic].join(" "),
          ]),
        ),
      ) +
        field(
          "product",
          "Product",
          select(
            "product",
            lookups.products.map((p) => [p.code, p.title]),
          ),
        ) +
        field(
          "ref",
          "Contract number",
          input("ref", "text", 'required maxlength="40"'),
        ) +
        field(
          "currency",
          "Currency",
          select(
            "currency",
            lookups.currencies.map((c) => [c, c]),
          ),
        ),
    ) +
    group(
      "Contract terms",
      field(
        "amount",
        "Principal",
        input("amount", "number", 'min="0.01" step="0.01" required'),
      ) +
        field(
          "rate",
          "Annual rate (%)",
          input("rate", "number", 'min="0" max="100" step="0.01" required'),
        ) +
        field("start", "Start date", input("start", "date", "required")) +
        field(
          "months",
          "Term in months",
          input("months", "number", 'min="1" max="120" required'),
        ) +
        field("end", "End date", input("end", "date", "required")),
    ) +
    '<label id="disburse" hidden>' +
    input("cashNow", "checkbox") +
    " Disburse loan in cash now (leave clear for ATM collection)</label>" +
    '<div class="actions"><button type="submit">Sign contract</button><button type="button" class="secondary" id="cancel">Cancel</button></div></form>';
  const form = root.querySelector("form"),
    f = form.elements;
  f.currency.value = "BYN";
  f.start.value = day;
  f.customer.required = true;
  f.product.required = true;
  const updateEnd = () => {
    f.end.value = anniversary(f.start.value, Number(f.months.value));
  };
  f.product.onchange = () => {
    const p = lookups.products.find((p) => p.code === f.product.value);
    if (!p) return;
    f.rate.value = p.rate;
    f.months.value = p.months;
    updateEnd();
    form.querySelector("#disburse").hidden = !["BULLET", "ANNUITY"].includes(
      p.code,
    );
  };
  f.start.onchange = updateEnd;
  f.months.oninput = updateEnd;
  root.querySelector("#cancel").onclick = () => contracts(lookups);
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = values(form);
    data.cashNow = f.cashNow.checked;
    if (
      data.start !== day ||
      anniversary(data.start, Number(data.months)) !== data.end
    ) {
      errors(form, { end: "Start on the bank date and match the term" });
      return;
    }
    try {
      const result = await api("/contracts", "POST", data);
      await contracts(lookups);
      notice("Contract opened");
      if (result.pan)
        root.querySelector("#detail").innerHTML =
          '<div class="surface"><h2>New ATM card</h2><p>Card number <strong id="issued-pan">' +
          esc(result.pan) +
          '</strong> · PIN <strong id="issued-pin">' +
          esc(result.pin) +
          "</strong></p><p>Record the PIN now. It is shown once.</p></div>";
    } catch (e) {
      errors(form, { [e.field || "form"]: e.message });
    }
  };
}

export async function ledger() {
  const data = await api("/report");
  root.innerHTML =
    title("General ledger") +
    '<form id="close" class="surface inline"><label for="date">Close through</label>' +
    input(
      "date",
      "date",
      'min="' +
        data.date +
        '" value="' +
        data.date +
        '" required style="width:auto"',
    ) +
    '<button>Close banking day</button><span id="error-date" class="error"></span></form>' +
    "<h2>Accounts · " +
    data.accounts.length +
    "</h2>" +
    table(
      [
        "Account",
        "Holder",
        "Chart entry",
        "Nature",
        "Debit",
        "Credit",
        "Book balance (BYN)",
        "ATM available",
      ],
      data.accounts.map((a) => [
        esc(a.num),
        esc(a.title),
        esc(a.chart_title),
        esc(a.nature),
        money(a.debit),
        money(a.credit),
        money(a.balance),
        a.available == null ? "—" : money(a.available),
      ]),
    ) +
    "<h2>Journal</h2>" +
    table(
      [
        "Entry",
        "Date",
        "Contract",
        "Operation",
        "Debit account",
        "Credit account",
        "BYN",
      ],
      [...data.journal]
        .reverse()
        .map((j) => [
          j.id,
          esc(j.booked),
          esc(j.ref || "—"),
          esc(j.event),
          esc(j.dr),
          esc(j.cr),
          money(j.amount),
        ]),
    );
  const form = root.querySelector("form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    try {
      const r = await api("/close", "POST", values(form));
      document.querySelector("#clock").textContent = r.date;
      await ledger();
      notice("Closed through " + r.date);
    } catch (error) {
      errors(form, { date: error.message });
    }
  };
}
