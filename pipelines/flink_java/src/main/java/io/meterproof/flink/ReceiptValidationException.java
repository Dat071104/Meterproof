package io.meterproof.flink;

class ReceiptValidationException extends IllegalArgumentException {
  private final String reason;

  ReceiptValidationException(String reason, String message) {
    super(message);
    this.reason = reason;
  }

  String reasonCode() {
    return reason;
  }
}
