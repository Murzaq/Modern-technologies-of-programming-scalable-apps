import { api, notice } from "./ui.js";
import { customers } from "./customers.js";
import { contracts, ledger } from "./banking.js";
import { atm } from "./atm.js";

let leave = null;
async function route() {
  try {
    if (leave) {
      await leave();
      leave = null;
    }
    notice("");
    const key = location.hash.slice(1) || "customers";
    document.querySelectorAll("nav a").forEach((link) => {
      if (link.hash === "#" + key) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    const [lookups, report] = await Promise.all([
      api("/lookups"),
      api("/report"),
    ]);
    document.querySelector("#clock").textContent = report.date;
    if (key === "contracts") await contracts(lookups);
    else if (key === "ledger") await ledger();
    else if (key === "atm") {
      await api("/atm/eject", "POST");
      leave = atm();
    } else await customers(lookups);
  } catch (e) {
    notice(e.message);
  }
}
window.addEventListener("hashchange", route);
route();
