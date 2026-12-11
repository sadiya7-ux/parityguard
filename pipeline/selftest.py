from pathlib import Path

from pipeline.docker_verifier import docker_verify

ref = Path("cobol/reference/cbact04c_ref.py")
r = docker_verify(ref, "CBACT04C")
print("reference parity:", r.parity, "| mismatches:", r.field_mismatches, "| exec_ok:", r.execution_ok)

src = ref.read_text(encoding="utf-8")
bad_src = src.replace("ROUND_DOWN", "ROUND_HALF_UP")
if bad_src != src:
    bad = Path("data/bad_ref.py")
    bad.write_text(bad_src, encoding="utf-8")
    r2 = docker_verify(bad, "CBACT04C")
    print("broken copy parity:", r2.parity, "| mismatches:", r2.field_mismatches)
    bad.unlink()
else:
    print("no ROUND_DOWN in reference file; skipped the broken-copy check")
