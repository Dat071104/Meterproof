package io.meterproof.flink;

class SidecarValidationException extends IllegalArgumentException {
  SidecarValidationException(String message) {
    super(message);
  }
}
