package bank;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

@org.springframework.context.annotation.Profile("!bank-service")
@Component
@ConditionalOnProperty(name = "bank.seed-customers", havingValue = "true")
class DemoCustomers implements ApplicationRunner {
  private final Customers customers;
  private final ObjectMapper json;

  DemoCustomers(Customers customers, ObjectMapper json) {
    this.customers = customers;
    this.json = json;
  }

  public void run(ApplicationArguments args) throws Exception {
    try (var stream = new ClassPathResource("demo-customers.json").getInputStream()) {
      List<Map<String, String>> rows = json.readValue(stream, new TypeReference<>() {});
      rows.forEach(customers::add);
    }
  }
}
