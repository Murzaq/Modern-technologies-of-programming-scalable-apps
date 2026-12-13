export const root = document.querySelector("#workspace");
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
export const money = (value) =>
  Number(value).toLocaleString("en-GB", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
export async function api(path, method = "GET", body) {
  const response = await fetch("/api" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok)
    throw Object.assign(new Error(data?.message || "Request failed"), {
      field: data?.field,
      status: response.status,
    });
  return data;
}
export function notice(text = "") {
  document.querySelector("#notice").textContent = text;
}
export function title(name, action = "") {
  return '<div class="title"><h1>' + esc(name) + "</h1>" + action + "</div>";
}
export function table(head, rows, empty = "No records yet") {
  if (!rows.length)
    return '<div class="surface empty">' + esc(empty) + "</div>";
  return (
    '<div class="sheet"><table><thead><tr>' +
    head.map((v) => "<th>" + esc(v) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (row) =>
          "<tr>" +
          row.map((cell) => "<td>" + cell + "</td>").join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
export function field(key, label, control) {
  return (
    '<div class="field"><label for="' +
    key +
    '">' +
    esc(label) +
    "</label>" +
    control +
    '<span class="error" id="error-' +
    key +
    '" role="alert"></span></div>'
  );
}
export function input(key, type = "text", attrs = "") {
  return (
    '<input id="' +
    key +
    '" name="' +
    key +
    '" type="' +
    type +
    '" ' +
    attrs +
    ">"
  );
}
export function select(key, options) {
  return (
    '<select id="' +
    key +
    '" name="' +
    key +
    '"><option value="">Choose…</option>' +
    options
      .map(([k, v]) => '<option value="' + esc(k) + '">' + esc(v) + "</option>")
      .join("") +
    "</select>"
  );
}
export function errors(form, messages) {
  for (const node of form.querySelectorAll(".error")) node.textContent = "";
  for (const node of form.querySelectorAll("[aria-invalid]"))
    node.removeAttribute("aria-invalid");
  for (const [key, message] of Object.entries(messages)) {
    const node = form.querySelector("#error-" + CSS.escape(key));
    if (node) {
      node.textContent = message;
      form
        .querySelector('[name="' + key + '"]')
        ?.setAttribute("aria-invalid", "true");
    } else notice(message);
  }
  form.querySelector("[aria-invalid]")?.focus();
}
export const group = (name, body) =>
  "<fieldset><legend>" +
  esc(name) +
  '</legend><div class="grid">' +
  body +
  "</div></fieldset>";
export const values = (form) => Object.fromEntries(new FormData(form));
