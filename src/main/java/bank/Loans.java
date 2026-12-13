package bank;

import java.math.*;
import java.time.LocalDate;
import java.util.*;

class Loans {
  static final MathContext PRECISION = MathContext.DECIMAL128;

  static BigDecimal money(BigDecimal value) {
    return value.setScale(2, RoundingMode.HALF_UP);
  }

  record Payment(
      LocalDate due,
      BigDecimal opening,
      BigDecimal interest,
      BigDecimal principal,
      BigDecimal payment,
      BigDecimal remaining) {}

  static List<Payment> schedule(
      LocalDate start, int months, BigDecimal amount, BigDecimal rate, boolean annuity) {
    BigDecimal monthly = rate.divide(new BigDecimal("1200"), PRECISION);
    BigDecimal payment = money(amount.divide(BigDecimal.valueOf(months), PRECISION));
    if (annuity && monthly.signum() > 0) {
      BigDecimal factor = BigDecimal.ONE.add(monthly).pow(months, PRECISION);
      payment =
          money(
              amount
                  .multiply(monthly)
                  .multiply(factor)
                  .divide(factor.subtract(BigDecimal.ONE), PRECISION));
    }
    var result = new ArrayList<Payment>();
    BigDecimal balance = amount;
    for (int month = 1; month <= months; month++) {
      var interest = money(balance.multiply(monthly));
      BigDecimal principal = annuity ? payment.subtract(interest).min(balance) : BigDecimal.ZERO;
      if (month == months) principal = balance;
      var remaining = balance.subtract(principal);
      result.add(
          new Payment(
              start.plusMonths(month),
              balance,
              interest,
              principal,
              interest.add(principal),
              remaining));
      balance = remaining;
    }
    return result;
  }
}
