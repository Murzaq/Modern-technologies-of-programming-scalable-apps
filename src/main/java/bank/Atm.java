package bank;

import jakarta.servlet.http.HttpSession;
import java.math.BigDecimal;
import java.security.*;
import java.util.*;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@org.springframework.context.annotation.Profile("!customer-service")
@RestController
@RequestMapping("/api/atm")
class Atm {
  record Insert(String pan) {}

  record Pin(String pin) {}

  record Operation(String type, String amount) {}

  private static final SecureRandom RANDOM = new SecureRandom();
  private final Ledger ledger;
  private final JdbcTemplate db;

  Atm(Ledger ledger, JdbcTemplate db) {
    this.ledger = ledger;
    this.db = db;
  }

  private static byte[] derive(String pin, byte[] salt) {
    try {
      var spec = new PBEKeySpec(pin.toCharArray(), salt, 60000, 256);
      return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();
    } catch (GeneralSecurityException error) {
      throw new IllegalStateException(error);
    }
  }

  static Map<String, String> issue(JdbcTemplate db, String ref, String principal) {
    String pan = "990" + principal;
    String pin = String.format(Locale.ROOT, "%04d", RANDOM.nextInt(10000));
    byte[] salt = new byte[16];
    RANDOM.nextBytes(salt);
    var base64 = Base64.getEncoder();
    String hash = base64.encodeToString(salt) + "." + base64.encodeToString(derive(pin, salt));
    db.update("insert into card values(?,?,?)", pan, hash, ref);
    return Map.of("pan", pan, "pin", pin);
  }

  @PostMapping("/insert")
  void insert(@RequestBody Insert card, HttpSession session) {
    synchronized (session) {
      Contracts.require(
          session.getAttribute("pan") == null, "pan", "Return the inserted card first");
      Contracts.require(
          card.pan != null && card.pan.matches("[0-9]{16}"), "pan", "Enter a 16-digit card number");
      Contracts.require(
          db.queryForObject("select count(*) from card where pan=?", Integer.class, card.pan) > 0,
          "pan",
          "Unknown card");
      session.setAttribute("pan", card.pan);
      session.setAttribute("tries", 0);
    }
  }

  @PostMapping("/pin")
  void verify(@RequestBody Pin input, HttpSession session) {
    synchronized (session) {
      String pan = (String) session.getAttribute("pan");
      if (pan == null) throw new Problem(401, "pan", "Insert a card");
      String stored = db.queryForObject("select pin_hash from card where pan=?", String.class, pan);
      String[] parts = stored.split("[.]");
      var decoder = Base64.getDecoder();
      boolean valid =
          input.pin != null
              && input.pin.matches("[0-9]{4}")
              && MessageDigest.isEqual(
                  decoder.decode(parts[1]), derive(input.pin, decoder.decode(parts[0])));
      if (!valid) {
        session.removeAttribute("verified");
        int tries = (Integer) session.getAttribute("tries") + 1;
        if (tries >= 3) {
          session.invalidate();
          throw new Problem(403, "pan", "Session ended after three incorrect PINs");
        }
        session.setAttribute("tries", tries);
        throw new Problem(401, "pin", "Incorrect PIN. Attempts remaining: " + (3 - tries));
      }
      session.setAttribute("tries", 0);
      session.setAttribute("verified", true);
    }
  }

  @PostMapping("/operation")
  @Transactional
  Map<String, Object> operate(@RequestBody Operation op, HttpSession session) {
    String pan;
    synchronized (session) {
      if (!Boolean.TRUE.equals(session.getAttribute("verified")))
        throw new Problem(401, "pin", "Enter PIN for this operation");
      pan = (String) session.getAttribute("pan");
      session.removeAttribute("verified");
    }
    var date = ledger.today(true);
    var account =
        db.queryForMap(
            "select a.ref,a.principal,a.closed from agreement a join card c on c.ref=a.ref where"
                + " c.pan=?",
            pan);
    String ref = (String) account.get("ref"), principal = (String) account.get("principal");
    Contracts.require(!Boolean.TRUE.equals(account.get("closed")), "pan", "Loan has matured");
    BigDecimal available = ledger.balance(principal).negate();
    Contracts.require(
        "balance".equals(op.type) || "withdraw".equals(op.type), "type", "Unknown operation");
    BigDecimal amount = BigDecimal.ZERO;
    if ("withdraw".equals(op.type)) {
      Contracts.require(
          op.amount != null && op.amount.matches("[0-9]{1,14}"),
          "amount",
          "Enter a nonnegative whole amount");
      amount = new BigDecimal(op.amount);
      Contracts.require(amount.compareTo(available) <= 0, "amount", "Insufficient available funds");
      ledger.post(date, ref, "ATM_WITHDRAWAL", principal, ledger.cash(), amount);
    }
    return Map.of(
        "date",
        date,
        "type",
        op.type,
        "account",
        principal,
        "ref",
        ref,
        "amount",
        amount,
        "balance",
        available.subtract(amount),
        "currency",
        "BYN",
        "cardEnding",
        pan.substring(12));
  }

  @PostMapping("/eject")
  void eject(HttpSession session) {
    session.invalidate();
  }
}
