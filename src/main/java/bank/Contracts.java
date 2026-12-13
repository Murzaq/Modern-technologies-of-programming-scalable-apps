package bank;

import java.math.*;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@org.springframework.context.annotation.Profile("!customer-service")
@RestController
@RequestMapping("/api")
class Contracts {
  record Form(
      String ref,
      Long customer,
      String product,
      String currency,
      LocalDate start,
      LocalDate end,
      Integer months,
      BigDecimal amount,
      BigDecimal rate,
      Boolean cashNow) {}

  record Closing(LocalDate date) {}

  record Deal(
      String ref,
      String product,
      LocalDate start,
      LocalDate end,
      BigDecimal amount,
      BigDecimal rate,
      String principal,
      String interest) {
    boolean deposit() {
      return product.equals("DEMAND") || product.equals("TERM");
    }
  }

  final Ledger ledger;
  final JdbcTemplate db;

  Contracts(Ledger ledger, JdbcTemplate db) {
    this.ledger = ledger;
    this.db = db;
  }

  @GetMapping("/report")
  @Transactional
  Map<String, Object> report() {
    ledger.today(true);
    return ledger.report();
  }

  @GetMapping("/contracts")
  List<Map<String, Object>> list() {
    return db.queryForList(
        "select a.*,c.pan from agreement a left join card c on c.ref=a.ref order by a.ref");
  }

  @GetMapping("/contracts/{ref}/schedule")
  List<Map<String, Object>> schedule(@PathVariable("ref") String ref) {
    return db.queryForList("select * from installment where ref=? order by due", ref);
  }

  static void require(boolean valid, String field, String message) {
    if (!valid) throw new Problem(field, message);
  }

  static boolean decimals(BigDecimal n, int places) {
    return n != null && n.stripTrailingZeros().scale() <= places;
  }

  @PostMapping("/contracts")
  @Transactional
  Map<String, Object> open(@RequestBody Form f) {
    LocalDate today = ledger.today(true);
    require(
        f.ref != null && f.ref.matches("[A-Za-z0-9_-]{1,40}"),
        "ref",
        "Use 1–40 letters, digits, hyphens or underscores");
    require(
        db.queryForObject("select count(*) from agreement where ref=?", Integer.class, f.ref) == 0,
        "ref",
        "Contract number already used");
    require(f.customer != null, "customer", "Select a customer");
    var names =
        db.queryForList(
            "select concat(surname,' ',given,' ',patronymic) from customer where id=?",
            String.class,
            f.customer);
    require(!names.isEmpty(), "customer", "Unknown customer");
    require("BYN".equals(f.currency), "currency", "Select BYN");
    require(
        f.product != null
            && db.queryForObject(
                    "select count(*) from product where code=?", Integer.class, f.product)
                > 0,
        "product",
        "Unknown product");
    require(today.equals(f.start), "start", "Start on the current banking date");
    require(f.months != null && f.months >= 1 && f.months <= 120, "months", "Select 1–120 months");
    require(f.start.plusMonths(f.months).equals(f.end), "end", "End date must agree with the term");
    require(
        decimals(f.amount, 2)
            && f.amount.signum() > 0
            && f.amount.compareTo(new BigDecimal("999999999999.99")) <= 0,
        "amount",
        "Invalid principal");
    require(
        decimals(f.rate, 2) && f.rate.signum() >= 0 && f.rate.compareTo(new BigDecimal("100")) <= 0,
        "rate",
        "Rate must be 0–100%");
    boolean deposit = f.product.equals("TERM") || f.product.equals("DEMAND");
    if (!deposit)
      require(
          ledger.balance(ledger.fund()).compareTo(f.amount) >= 0,
          "amount",
          "Insufficient development funds");
    String principal =
        ledger.account(
            switch (f.product) {
              case "TERM" -> "3414";
              case "DEMAND" -> "3404";
              default -> "2400";
            },
            names.getFirst());
    String interest =
        ledger.account(
            switch (f.product) {
              case "TERM" -> "3471";
              case "DEMAND" -> "3470";
              default -> "2470";
            },
            names.getFirst());
    db.update(
        "insert into"
            + " agreement(ref,customer_id,product,currency,start_date,end_date,months,amount,rate,principal,interest)"
            + " values(?,?,?,?,?,?,?,?,?,?,?)",
        f.ref,
        f.customer,
        f.product,
        f.currency,
        f.start,
        f.end,
        f.months,
        f.amount,
        f.rate,
        principal,
        interest);
    var result = new LinkedHashMap<String, Object>();
    result.put("ref", f.ref);
    if (deposit) {
      ledger.post(today, f.ref, "DEPOSIT_CASH", ledger.cash(), principal, f.amount);
      ledger.post(today, f.ref, "DEPOSIT_TO_FUND", principal, ledger.fund(), f.amount);
    } else {
      ledger.post(today, f.ref, "LOAN_ALLOCATION", ledger.fund(), principal, f.amount);
      if (Boolean.TRUE.equals(f.cashNow))
        ledger.post(today, f.ref, "CASH_DISBURSEMENT", principal, ledger.cash(), f.amount);
      for (var p : Loans.schedule(today, f.months, f.amount, f.rate, f.product.equals("ANNUITY")))
        db.update(
            "insert into installment(ref,due,opening,interest,principal,payment,remaining)"
                + " values(?,?,?,?,?,?,?)",
            f.ref,
            p.due(),
            p.opening(),
            p.interest(),
            p.principal(),
            p.payment(),
            p.remaining());
      result.putAll(Atm.issue(db, f.ref, principal));
    }
    return result;
  }

  List<Deal> active() {
    return db.query(
        "select * from agreement where closed=false order by ref",
        (r, i) ->
            new Deal(
                r.getString("ref"),
                r.getString("product"),
                r.getDate("start_date").toLocalDate(),
                r.getDate("end_date").toLocalDate(),
                r.getBigDecimal("amount"),
                r.getBigDecimal("rate"),
                r.getString("principal"),
                r.getString("interest")));
  }

  BigDecimal accrued(Deal d, LocalDate day) {
    long days = ChronoUnit.DAYS.between(d.start, day);
    return d.amount
        .multiply(d.rate)
        .multiply(BigDecimal.valueOf(days))
        .divide(new BigDecimal("36500"), 2, RoundingMode.HALF_UP);
  }

  void settleDeposit(Deal d, LocalDate day, boolean finish) {
    ledger.post(
        day, d.ref, "DEPOSIT_INTEREST_PAID", d.interest, ledger.cash(), ledger.balance(d.interest));
    if (finish) {
      ledger.post(day, d.ref, "DEPOSIT_RELEASE", ledger.fund(), d.principal, d.amount);
      ledger.post(day, d.ref, "DEPOSIT_RETURN", d.principal, ledger.cash(), d.amount);
      finish(d.ref);
    }
  }

  void closeDepositDay(Deal d, LocalDate day) {
    ledger.post(
        day,
        d.ref,
        "DEPOSIT_ACCRUAL",
        ledger.fund(),
        d.interest,
        accrued(d, day).subtract(accrued(d, day.minusDays(1))));
    int elapsed =
        (day.getYear() - d.start.getYear()) * 12 + day.getMonthValue() - d.start.getMonthValue();
    boolean anniversary = d.start.plusMonths(elapsed).equals(day);
    if (day.equals(d.end) || (d.product.equals("DEMAND") && anniversary))
      settleDeposit(d, day, day.equals(d.end));
  }

  void closeLoanDay(Deal d, LocalDate day) {
    var due =
        db.queryForList(
            "select principal,interest from installment where ref=? and due=? and paid=false",
            d.ref,
            day);
    if (due.isEmpty()) return;
    var interest = (BigDecimal) due.getFirst().get("interest");
    var principal = (BigDecimal) due.getFirst().get("principal");
    ledger.post(day, d.ref, "LOAN_INTEREST_DUE", d.interest, ledger.fund(), interest);
    ledger.post(day, d.ref, "LOAN_INTEREST_PAID", ledger.cash(), d.interest, interest);
    if (day.equals(d.end)) {
      var unclaimed = ledger.balance(d.principal).negate();
      ledger.post(day, d.ref, "FINAL_CASH_DISBURSEMENT", d.principal, ledger.cash(), unclaimed);
    }
    ledger.post(day, d.ref, "LOAN_PRINCIPAL_PAID", ledger.cash(), d.principal, principal);
    ledger.post(day, d.ref, "LOAN_PRINCIPAL_TO_FUND", d.principal, ledger.fund(), principal);
    db.update("update installment set paid=true where ref=? and due=?", d.ref, day);
    if (day.equals(d.end)) finish(d.ref);
  }

  private void finish(String ref) {
    db.update("update agreement set closed=true where ref=?", ref);
  }

  @PostMapping("/contracts/{ref}/redeem")
  @Transactional
  void redeem(@PathVariable("ref") String ref) {
    LocalDate day = ledger.today(true);
    Deal d =
        active().stream()
            .filter(a -> a.ref.equals(ref))
            .findFirst()
            .orElseThrow(() -> new Problem("ref", "No active contract"));
    require(d.product.equals("DEMAND"), "product", "Only demand deposits permit early redemption");
    settleDeposit(d, day, true);
  }

  @PostMapping("/close")
  @Transactional
  Map<String, Object> close(@RequestBody Closing request) {
    LocalDate from = ledger.today(true);
    require(
        request.date != null && !request.date.isBefore(from),
        "date",
        "Select the current or a later date");
    require(!request.date.isAfter(from.plusYears(10)), "date", "Close up to ten years per request");
    for (LocalDate day = from.plusDays(1); !day.isAfter(request.date); day = day.plusDays(1)) {
      for (Deal d : active()) {
        if (d.deposit()) closeDepositDay(d, day);
        else closeLoanDay(d, day);
      }
    }
    db.update("update banking_day set today=? where id=1", request.date);
    return ledger.report();
  }
}
