package bank;

import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import java.util.concurrent.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;

@SpringBootTest(
    properties = "bank.seed-customers=false",
    webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class BankTest {
  @Autowired TestRestTemplate http;
  @Autowired JdbcTemplate db;
  @Autowired Ledger ledger;

  Map<String, String> customer(String number) {
    var row = new LinkedHashMap<String, String>();
    row.put("surname", "Печерский");
    row.put("given", "Максим");
    row.put("patronymic", "Дмитриевич");
    row.put("birth", "1999-02-28");
    row.put("sex", "Male");
    row.put("series", "MP");
    row.put("passport", number);
    row.put("issuer", "Training office");
    row.put("issued", "2020-03-01");
    row.put("identity_no", number + "A123AB1");
    row.put("birthplace", "Минск");
    row.put("city", "Минск");
    row.put("address", "Demo 1");
    row.put("marital", "Single");
    row.put("citizenship", "Belarus");
    row.put("disability", "None");
    row.put("pensioner", "false");
    row.put("military", "true");
    return row;
  }

  List<Map<String, Object>> snapshot() {
    return db.queryForList("select * from customer order by id");
  }

  void rejected(Map<String, String> row, String field) {
    var before = snapshot();
    var result = http.postForEntity("/api/customers", row, Map.class);
    assertTrue(result.getStatusCode().is4xxClientError(), field + " " + result);
    assertEquals(field, result.getBody().get("field"));
    assertEquals(before, snapshot(), "A rejected write changed H2");
  }

  @Test
  void restDefenseWithDirectH2Checks() {
    var full = customer("7100001");
    full.putAll(
        Map.of(
            "home",
            "+375171234567",
            "mobile",
            "+375291234567",
            "income",
            "2500.50",
            "email",
            "demo@example.org"));
    var result = http.postForEntity("/api/customers", full, Map.class);
    assertEquals(HttpStatus.CREATED, result.getStatusCode());
    rejected(full, "passport");
    var samePassport = new LinkedHashMap<>(full);
    samePassport.put("surname", "Другой");
    samePassport.put("identity_no", "7100002A123AB1");
    rejected(samePassport, "passport");
    var sameIdentity = new LinkedHashMap<>(full);
    sameIdentity.put("surname", "Другой");
    sameIdentity.put("passport", "7100002");
    rejected(sameIdentity, "identity_no");
    var valid = customer("7100003");
    for (String field : valid.keySet()) {
      var missing = new LinkedHashMap<>(valid);
      missing.remove(field);
      rejected(missing, field);
    }
    for (var pair :
        List.of(
            List.of("surname", "1234"),
            List.of("given", " "),
            List.of("birth", "text"),
            List.of("birth", "2015-02-31"),
            List.of("birth", "2015-02-29"),
            List.of("issued", "2021-02-29"),
            List.of("series", "M1"),
            List.of("passport", "12345AB"),
            List.of("identity_no", "ABCDEFGHIJKLMN"),
            List.of("home", "123"),
            List.of("mobile", "123"),
            List.of("email", "invalid"),
            List.of("income", "-1"),
            List.of("city", "Unknown"),
            List.of("military", "maybe"),
            List.of("sex", "Unknown"))) {
      var bad = new LinkedHashMap<>(valid);
      bad.put(pair.get(0), pair.get(1));
      rejected(bad, pair.get(0));
    }
    assertEquals(
        HttpStatus.CREATED, http.postForEntity("/api/customers", valid, Map.class).getStatusCode());
    assertEquals(
        1,
        db.queryForObject(
            "select count(*) from customer where passport=? and email is null",
            Integer.class,
            valid.get("passport")));
  }

  @Test
  void concurrentDayCloseIsAtomicAndAccountNumbersValidate() throws Exception {
    var row = customer("8100001");
    var customer = http.postForObject("/api/customers", row, Map.class);
    LocalDate start = LocalDate.parse("2026-01-01");
    Map<String, Object> form =
        new HashMap<>(
            Map.of(
                "customer",
                customer.get("id"),
                "ref",
                "RACE",
                "product",
                "DEMAND",
                "currency",
                "BYN",
                "start",
                start,
                "end",
                start.plusMonths(2),
                "months",
                2,
                "rate",
                3,
                "amount",
                36500));
    assertEquals(
        HttpStatus.OK, http.postForEntity("/api/contracts", form, Map.class).getStatusCode());
    var date = Map.of("date", "2026-01-02");
    try (var executor = Executors.newFixedThreadPool(2)) {
      var a = executor.submit(() -> http.postForEntity("/api/close", date, Map.class));
      var b = executor.submit(() -> http.postForEntity("/api/close", date, Map.class));
      assertEquals(HttpStatus.OK, a.get().getStatusCode());
      assertEquals(HttpStatus.OK, b.get().getStatusCode());
    }
    assertEquals(
        1,
        db.queryForObject(
            "select count(*) from journal where event='DEPOSIT_ACCRUAL'", Integer.class));
    assertEquals(
        0,
        new BigDecimal("3.00")
            .compareTo(
                db.queryForObject(
                    "select amount from journal where event='DEPOSIT_ACCRUAL'", BigDecimal.class)));
    for (String num : db.queryForList("select num from account", String.class)) {
      assertTrue(num.matches("[0-9]{13}"));
      int weighted = 0;
      for (int i = 0; i < 13; i++) weighted += (num.charAt(i) - '0') * (i % 2 == 0 ? 1 : 3);
      assertEquals(0, weighted % 10);
    }
    int count = db.queryForObject("select count(*) from account", Integer.class);
    form.put("ref", "INVALID");
    form.put("start", "2026-01-02");
    form.put("end", "2026-03-02");
    for (var change :
        Map.<String, Object>of(
                "product",
                "UNKNOWN",
                "currency",
                "USD",
                "end",
                "2026-04-04",
                "rate",
                -1,
                "amount",
                "1.111",
                "customer",
                -1,
                "months",
                0,
                "ref",
                "RACE")
            .entrySet()) {
      var invalid = new HashMap<>(form);
      invalid.put(change.getKey(), change.getValue());
      var response = http.postForEntity("/api/contracts", invalid, Map.class);
      assertTrue(response.getStatusCode().is4xxClientError());
      assertEquals(change.getKey(), response.getBody().get("field"));
      assertEquals(count, db.queryForObject("select count(*) from account", Integer.class));
    }
    assertEquals(
        HttpStatus.OK,
        http.postForEntity("/api/contracts/RACE/redeem", null, Void.class).getStatusCode());
    assertEquals(
        true, db.queryForObject("select closed from agreement where ref='RACE'", Boolean.class));
    assertEquals(
        0,
        new BigDecimal("3.00")
            .compareTo(
                db.queryForObject(
                    "select amount from journal where ref='RACE' and event='DEPOSIT_INTEREST_PAID'",
                    BigDecimal.class)));
    assertTrue(
        http.postForEntity("/api/contracts/RACE/redeem", null, Map.class)
            .getStatusCode()
            .is4xxClientError());
    form.put("ref", "FIXED");
    form.put("product", "TERM");
    assertEquals(
        HttpStatus.OK, http.postForEntity("/api/contracts", form, Map.class).getStatusCode());
    assertTrue(
        http.postForEntity("/api/contracts/FIXED/redeem", null, Map.class)
            .getStatusCode()
            .is4xxClientError());
  }

  @Test
  void annuityRoundingAndCalendarAnchors() {
    var rows =
        Loans.schedule(
            LocalDate.of(2028, 1, 31), 3, new BigDecimal("1200"), new BigDecimal("12"), true);
    assertEquals(
        List.of("2028-02-29", "2028-03-31", "2028-04-30"),
        rows.stream().map(p -> p.due().toString()).toList());
    assertEquals(
        List.of("408.03", "408.03", "408.02"),
        rows.stream().map(p -> p.payment().toString()).toList());
    var free =
        Loans.schedule(
            LocalDate.of(2026, 1, 1), 3, new BigDecimal("100.00"), BigDecimal.ZERO, true);
    assertEquals(new BigDecimal("33.34"), free.getLast().payment());
  }
}
