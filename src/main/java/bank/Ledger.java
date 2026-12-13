package bank;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@org.springframework.context.annotation.Profile("!customer-service")
@Service
class Ledger implements ApplicationRunner {
  private final JdbcTemplate db;
  private final String dataset;
  private final LocalDate start;
  private String cash, fund;

  String cash() {
    return cash;
  }

  String fund() {
    return fund;
  }

  Ledger(
      JdbcTemplate db,
      @Value("${bank.dataset}") String dataset,
      @Value("${bank.start}") String start) {
    this.db = db;
    this.dataset = dataset;
    this.start = LocalDate.parse(start);
  }

  @Override
  @Transactional
  public void run(ApplicationArguments args) {
    BigDecimal capital =
        switch (dataset) {
          case "deposit" -> new BigDecimal("1000000");
          case "combined" -> new BigDecimal("100000000000");
          default -> throw new IllegalArgumentException("BANK_DATASET must be deposit or combined");
        };
    var opening = db.queryForList("select dr,cr,amount from journal where event='OPENING'");
    if (!opening.isEmpty()) {
      var row = opening.getFirst();
      if (((BigDecimal) row.get("amount")).compareTo(capital) != 0)
        throw new IllegalStateException("Select the dataset already used by this ledger");
      cash = (String) row.get("dr");
      fund = (String) row.get("cr");
      return;
    }
    db.update("insert into banking_day values(1,?)", start);
    cash = account("1010", "Bank cash");
    fund = account("7327", "Bank development fund");
    post(start, null, "OPENING", cash, fund, capital);
  }

  LocalDate today(boolean lock) {
    return db.queryForObject(
        "select today from banking_day where id=1" + (lock ? " for update" : ""), LocalDate.class);
  }

  static String accountNumber(String code, long serial) {
    String base = code + String.format(Locale.ROOT, "%08d", serial);
    int sum = 0;
    for (int i = 0; i < base.length(); i++) sum += (base.charAt(i) - '0') * (i % 2 == 0 ? 1 : 3);
    return base + ((10 - sum % 10) % 10);
  }

  String account(String code, String title) {
    String number =
        accountNumber(code, db.queryForObject("select next value for account_seq", Long.class));
    db.update("insert into account values(?,?,?,'BYN')", number, code, title);
    return number;
  }

  BigDecimal balance(String number) {
    return db.queryForObject("select balance from balances where num=?", BigDecimal.class, number);
  }

  void post(
      LocalDate date, String ref, String event, String debit, String credit, BigDecimal amount) {
    if (amount.signum() == 0) return;
    db.update(
        "insert into journal(booked,ref,event,dr,cr,amount) values(?,?,?,?,?,?)",
        date,
        ref,
        event,
        debit,
        credit,
        amount);
  }

  Map<String, Object> report() {
    return Map.of(
        "date",
        today(false),
        "dataset",
        dataset,
        "accounts",
        db.queryForList(
            "select b.*, case when b.code='2400' then -b.balance end as available from balances b"
                + " order by num"),
        "journal",
        db.queryForList("select * from journal order by id"));
  }
}
