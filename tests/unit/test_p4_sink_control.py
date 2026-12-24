"""F3 control must disable stable replay effects, never arithmetic/hash corruption."""

from pathlib import Path

from tools.meterproof.p4_sink_mutant_lab import disable_effect_idempotency


def test_control_removes_real_conditional_boundary_and_scopes_effects_by_attempt():
    path = Path("pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java")
    original = path.read_text()
    mutant = disable_effect_idempotency(original)
    assert "if (inserted > 0)" not in mutant
    assert 'entry.getKey() + "::attempt::" + readAttempt' in mutant
    assert "billable_units" not in mutant
    assert "jsonb_set" not in mutant
    assert "candidate_sha256" in mutant
    assert 'caseId.indexOf("::attempt::")' in mutant
    assert path.read_text() == original
