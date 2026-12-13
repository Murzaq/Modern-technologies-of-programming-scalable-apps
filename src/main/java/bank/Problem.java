package bank;

import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

class Problem extends RuntimeException {
  final String field;
  final int status;

  Problem(String field, String message) {
    this(400, field, message);
  }

  Problem(int status, String field, String message) {
    super(message);
    this.field = field;
    this.status = status;
  }
}

@RestControllerAdvice
class Problems {
  @ExceptionHandler(Problem.class)
  ResponseEntity<?> invalid(Problem error) {
    return ResponseEntity.status(error.status)
        .body(Map.of("field", error.field, "message", error.getMessage()));
  }
}
