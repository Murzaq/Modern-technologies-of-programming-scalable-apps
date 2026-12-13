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
} from "./ui.js";

const sections = {
  "Personal details": {
    surname: "Surname",
    given: "Given name",
    patronymic: "Patronymic",
    birth: "Birth date",
    sex: "Sex",
    birthplace: "Birthplace",
  },
  "Identity document": {
    series: "Passport series",
    passport: "Passport number",
    issuer: "Issued by",
    issued: "Issue date",
    identity_no: "Personal identification number",
  },
  "Residence and status": {
    city: "Residence city",
    address: "Residence address",
    marital: "Marital status",
    citizenship: "Citizenship",
    disability: "Disability",
    pensioner: "Pensioner",
    military: "Military liability",
  },
  "Optional details": {
    home: "Home phone",
    mobile: "Mobile phone",
    email: "Email",
    income: "Monthly income (BYN)",
  },
};
const optional = new Set(Object.keys(sections["Optional details"]));
const namePattern = /^[\p{L}]+(?:[ '’\-][\p{L}]+)*$/u;
const patterns = {
  surname: namePattern,
  given: namePattern,
  patronymic: namePattern,
  series: /^[A-Z]{2}$/,
  passport: /^\d{7}$/,
  identity_no: /^\d{7}[A-Z]\d{3}[A-Z]{2}\d$/,
  home: /^\+375\d{9}$/,
  mobile: /^\+375\d{9}$/,
  email: /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
  income: /^\d{1,14}(?:\.\d{1,2})?$/,
};
const hints = {
  birth: "YYYY-MM-DD",
  issued: "YYYY-MM-DD",
  series: "MP",
  passport: "1234567",
  identity_no: "1234567A123AB1",
  home: "+375171234567",
  mobile: "+375291234567",
};
const flags = new Set(["pensioner", "military"]);

function validate(data) {
  const result = {};
  for (const key of Object.keys(
    Object.assign({}, ...Object.values(sections)),
  )) {
    const value = String(data[key] ?? "").trim();
    if (!value && !optional.has(key)) result[key] = "Required field";
    else if (value && patterns[key] && !patterns[key].test(value))
      result[key] = "Invalid format";
    else if (key === "issued" || key === "birth") {
      const date = new Date(value + "T00:00:00Z");
      if (
        !/^\d{4}-\d{2}-\d{2}$/.test(value) ||
        isNaN(date) ||
        date.toISOString().slice(0, 10) !== value
      )
        result[key] = "Enter a real date (YYYY-MM-DD)";
      else if (value > new Date().toLocaleDateString("sv-SE"))
        result[key] = "Date cannot be in the future";
    }
  }
  if (!result.birth && !result.issued && data.issued < data.birth)
    result.issued = "Issue date precedes birth";
  return result;
}

export async function customers(lookups) {
  const list = await api("/customers");
  root.innerHTML =
    title("Customers", '<button id="new">Add customer</button>') +
    table(
      ["Customer", "Residence", "Passport", "Actions"],
      list.map((c) => [
        esc([c.surname, c.given, c.patronymic].join(" ")),
        esc(c.city),
        esc(c.series + " " + c.passport),
        '<button class="secondary" data-edit="' +
          c.id +
          '">Edit</button><button class="secondary" data-delete="' +
          c.id +
          '">Delete</button>',
      ]),
      "No customers. Add the first customer to open a contract.",
    );
  root.querySelector("#new").onclick = () => editor(lookups);
  root.querySelectorAll("[data-edit]").forEach(
    (button) =>
      (button.onclick = () =>
        editor(
          lookups,
          list.find((c) => c.id === Number(button.dataset.edit)),
        )),
  );
  root.querySelectorAll("[data-delete]").forEach(
    (button) =>
      (button.onclick = async () => {
        if (!confirm("Delete this customer?")) return;
        try {
          await api("/customers/" + button.dataset.delete, "DELETE");
          await customers(lookups);
          notice("Customer deleted");
        } catch (e) {
          notice(e.message);
        }
      }),
  );
}

function editor(lookups, row = {}) {
  notice();
  function control(key) {
    if (lookups[key])
      return select(
        key,
        lookups[key].map((v) => [v, v]),
      );
    if (key === "sex")
      return (
        '<div class="inline">' +
        ["Male", "Female"]
          .map(
            (v) =>
              '<label><input type="radio" name="sex" value="' +
              v +
              '"> ' +
              v +
              "</label>",
          )
          .join("") +
        "</div>"
      );
    if (flags.has(key))
      return (
        '<div class="inline">' +
        input(key, "checkbox") +
        '<span data-flag="' +
        key +
        '"></span><button type="button" class="secondary" data-no="' +
        key +
        '">Set no</button></div>'
      );
    const max = ["surname", "given", "patronymic"].includes(key) ? 80 : 160;
    return input(
      key,
      "text",
      'maxlength="' + max + '" placeholder="' + (hints[key] || "") + '"',
    );
  }
  root.innerHTML =
    title(row.id ? "Edit customer" : "Add customer") +
    '<form id="customer-form" novalidate>' +
    Object.entries(sections)
      .map(([name, fields]) =>
        group(
          name,
          Object.entries(fields)
            .map(([key, label]) => field(key, label, control(key)))
            .join(""),
        ),
      )
      .join("") +
    '<div class="actions"><button type="submit">Save customer</button><button type="button" class="secondary" id="cancel">Cancel</button></div></form>';
  const form = root.querySelector("form");
  for (const [key, value] of Object.entries(row)) {
    if (value != null && form.elements.namedItem(key) && !flags.has(key))
      form.elements.namedItem(key).value = value;
  }
  for (const key of flags) {
    const box = form.elements[key],
      label = form.querySelector('[data-flag="' + key + '"]');
    box.indeterminate = row[key] == null;
    box.checked = row[key] === true;
    const show = () => {
      label.textContent = box.indeterminate
        ? "Choose yes or no"
        : box.checked
          ? "Yes"
          : "No";
    };
    box.onchange = show;
    show();
    form.querySelector('[data-no="' + key + '"]').onclick = () => {
      box.checked = false;
      box.indeterminate = false;
      show();
    };
  }
  form.querySelector("#cancel").onclick = () => customers(lookups);
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = values(form);
    for (const key of flags)
      data[key] = form.elements[key].indeterminate
        ? ""
        : String(form.elements[key].checked);
    const invalid = validate(data);
    errors(form, invalid);
    if (Object.keys(invalid).length) return;
    try {
      await api(
        "/customers" + (row.id ? "/" + row.id : ""),
        row.id ? "PUT" : "POST",
        data,
      );
      await customers(lookups);
      notice("Customer saved");
    } catch (e) {
      errors(form, { [e.field || "form"]: e.message });
    }
  };
}
