package bank;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.*;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.simple.SimpleJdbcInsert;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@org.springframework.context.annotation.Profile("!bank-service")
@RestController
@RequestMapping("/api")
public class Customers {
  static final List<String> FIELDS =
      List.of(
          "surname",
          "given",
          "patronymic",
          "birth",
          "sex",
          "series",
          "passport",
          "issuer",
          "issued",
          "identity_no",
          "birthplace",
          "city",
          "address",
          "marital",
          "citizenship",
          "disability",
          "pensioner",
          "military",
          "home",
          "mobile",
          "email",
          "income");
  static final List<String> LOOKUPS = List.of("city", "marital", "citizenship", "disability");
  static final Set<String> OPTIONAL = Set.of("home", "mobile", "email", "income");
  private final JdbcTemplate db;
  private final SimpleJdbcInsert insert;

  Customers(JdbcTemplate db) {
    this.db = db;
    insert =
        new SimpleJdbcInsert(db)
            .withTableName("customer")
            .usingGeneratedKeyColumns("id")
            .usingColumns(FIELDS.toArray(String[]::new));
  }

  @GetMapping("/lookups")
  Map<String, Object> lookups() {
    var result = new LinkedHashMap<String, Object>();
    for (String table : LOOKUPS)
      result.put(
          table, db.queryForList("select name from " + table + " order by name", String.class));
    result.put("products", db.queryForList("select * from product order by code"));
    result.put("currencies", db.queryForList("select code from currency", String.class));
    return result;
  }

  @GetMapping("/customers")
  List<Map<String, Object>> list() {
    return db.queryForList("select * from customer order by surname,given,id");
  }

  private Object validate(String field, String raw) {
    String value = raw == null ? "" : raw.strip();
    if (value.isEmpty()) {
      if (OPTIONAL.contains(field)) return null;
      throw new Problem(field, "Required field");
    }
    String pattern =
        switch (field) {
          case "surname", "given", "patronymic" -> "[\\p{L}]+(?:[ '\\-’][\\p{L}]+)*";
          case "series" -> "[A-Z]{2}";
          case "passport" -> "[0-9]{7}";
          case "identity_no" -> "[0-9]{7}[A-Z][0-9]{3}[A-Z]{2}[0-9]";
          case "home", "mobile" -> "\\+375[0-9]{9}";
          case "email" -> "[^\\s@]+@[^\\s@]+\\.[^\\s@]+";
          case "income" -> "[0-9]{1,14}(?:\\.[0-9]{1,2})?";
          case "sex" -> "Male|Female";
          case "military", "pensioner" -> "true|false";
          default -> null;
        };
    if (pattern != null && !value.matches(pattern)) throw new Problem(field, "Invalid format");
    int limit = List.of("surname", "given", "patronymic").contains(field) ? 80 : 160;
    if (value.length() > limit) throw new Problem(field, "Value is too long");
    if (LOOKUPS.contains(field)
        && db.queryForObject(
                "select count(*) from " + field + " where name=?", Integer.class, value)
            == 0) throw new Problem(field, "Select a listed value");
    if (field.equals("birth") || field.equals("issued")) {
      try {
        if (!value.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}"))
          throw new DateTimeParseException("ISO date", value, 0);
        LocalDate date = LocalDate.parse(value);
        if (date.isAfter(LocalDate.now())) throw new Problem(field, "Date cannot be in the future");
        return date;
      } catch (DateTimeParseException e) {
        throw new Problem(field, "Enter a real date (YYYY-MM-DD)");
      }
    }
    if (field.equals("pensioner") || field.equals("military")) return Boolean.valueOf(value);
    if (field.equals("income")) return new BigDecimal(value);
    return value;
  }

  private Map<String, Object> clean(Map<String, String> input) {
    var values = new LinkedHashMap<String, Object>();
    for (String field : FIELDS) values.put(field, validate(field, input.get(field)));
    if (((LocalDate) values.get("issued")).isBefore((LocalDate) values.get("birth")))
      throw new Problem("issued", "Issue date precedes birth");
    return values;
  }

  private Problem duplicate(Map<String, Object> row, long exceptId) {
    boolean passport =
        db.queryForObject(
                "select count(*) from customer where series=? and passport=? and id<>?",
                Integer.class,
                row.get("series"),
                row.get("passport"),
                exceptId)
            > 0;
    return new Problem(
        409,
        passport ? "passport" : "identity_no",
        passport ? "Passport already registered" : "Personal ID already registered");
  }

  @PostMapping("/customers")
  @ResponseStatus(org.springframework.http.HttpStatus.CREATED)
  @Transactional
  Map<String, Long> add(@RequestBody Map<String, String> input) {
    var row = clean(input);
    try {
      return Map.of("id", insert.executeAndReturnKey(row).longValue());
    } catch (DataIntegrityViolationException e) {
      throw duplicate(row, -1);
    }
  }

  @PutMapping("/customers/{id}")
  @Transactional
  void edit(@PathVariable("id") long id, @RequestBody Map<String, String> input) {
    var row = clean(input);
    var params = new ArrayList<>(row.values());
    params.add(id);
    var set = String.join("=?,", FIELDS) + "=?";
    try {
      if (db.update("update customer set " + set + " where id=?", params.toArray()) == 0)
        throw new Problem(404, "id", "Unknown customer");
    } catch (DataIntegrityViolationException e) {
      throw duplicate(row, id);
    }
  }

  @DeleteMapping("/customers/{id}")
  @Transactional
  void remove(@PathVariable("id") long id) {
    try {
      if (db.update("delete from customer where id=?", id) == 0)
        throw new Problem(404, "id", "Unknown customer");
    } catch (DataIntegrityViolationException e) {
      throw new Problem(409, "id", "Customer has a contract");
    }
  }
}
