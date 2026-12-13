package bank;

import java.sql.SQLException;
import org.h2.tools.Server;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.*;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

@Configuration
@Profile("customer-service")
class CustomerDatabase {
  @Bean(destroyMethod = "stop")
  Server databaseServer(@Value("${bank.db-port:9092}") int port) throws SQLException {
    return Server.createTcpServer("-tcpPort", Integer.toString(port), "-tcpDaemon").start();
  }
}

/** Forward the branch desk's customer requests to the independent customer service. */
@RestController
@Profile("bank-service")
@RequestMapping("/api")
class CustomerGateway {
  private final RestClient client;

  CustomerGateway(@Value("${bank.customer-url:http://127.0.0.1:8081}") String base) {
    client = RestClient.builder().baseUrl(base + "/api").build();
  }

  private ResponseEntity<byte[]> forward(HttpMethod method, String path, byte[] body) {
    var request = client.method(method).uri(path);
    if (body != null) request.contentType(MediaType.APPLICATION_JSON).body(body);
    try {
      return request.exchange(
          (sent, received) ->
              ResponseEntity.status(received.getStatusCode())
                  .contentType(MediaType.APPLICATION_JSON)
                  .body(received.getBody().readAllBytes()));
    } catch (ResourceAccessException e) {
      throw new Problem(503, "service", "Customer service unavailable");
    }
  }

  @GetMapping("/lookups")
  ResponseEntity<byte[]> lookups() {
    return forward(HttpMethod.GET, "/lookups", null);
  }

  @GetMapping("/customers")
  ResponseEntity<byte[]> list() {
    return forward(HttpMethod.GET, "/customers", null);
  }

  @PostMapping("/customers")
  ResponseEntity<byte[]> add(@RequestBody byte[] body) {
    return forward(HttpMethod.POST, "/customers", body);
  }

  @PutMapping("/customers/{id}")
  ResponseEntity<byte[]> edit(@PathVariable("id") long id, @RequestBody byte[] body) {
    return forward(HttpMethod.PUT, "/customers/" + id, body);
  }

  @DeleteMapping("/customers/{id}")
  ResponseEntity<byte[]> delete(@PathVariable("id") long id) {
    return forward(HttpMethod.DELETE, "/customers/" + id, null);
  }
}
