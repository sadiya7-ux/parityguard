# Oracle Risk Validation: IBM Enterprise COBOL vs. GnuCOBOL

- **Oracle compiler:** `cobc (GnuCOBOL) 3.2+svn.5686`
- **Summary (`-std=ibm`):** **6 of 10 agree**, **4 of 10 disagree**
- **Summary (`-std=default`):** **7 of 10 agree**
- **Source COBOL harness:** `cobol/harnesses/ORACLE_RISK.cbl`

| Case | Category | Boundary Test | IBM Enterprise COBOL Expected | GnuCOBOL `-std=ibm` | GnuCOBOL `-std=default` | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `OR01` | rounding | `COMPUTE WS-MONTHLY-INT = (15.00 * 6.00) / 1200 without ROUNDED` | `0.07` | `0.07` | `0.07` | **AGREE** |
| `OR02` | rounding_sign | `COMPUTE WS-MONTHLY-INT = (-15.00 * 6.00) / 1200 without ROUNDED` | `-0.07` | `-0.07` | `-0.07` | **AGREE** |
| `OR03` | rounding | `COMPUTE WS-MONTHLY-INT ROUNDED = (15.00 * 6.00) / 1200` | `0.08` | `0.08` | `0.08` | **AGREE** |
| `OR04` | rounding_sign | `COMPUTE WS-MONTHLY-INT ROUNDED = (-15.00 * 6.00) / 1200` | `-0.08` | `-0.08` | `-0.08` | **AGREE** |
| `OR05` | overflow | `COMPUTE WS-INT = (740740734.33 * 2000.00) / 1200 into PIC S9(09)V99 without ON SIZE ERROR` | `234567890.55` | `234567890.55` | `234567890.55` | **AGREE** |
| `OR06` | size_error | `COMPUTE WS-INT = 1234567890.55 ON SIZE ERROR (prior value 12.34)` | `12.34\|Y` | `12.34\|Y` | `12.34\|Y` | **AGREE** |
| `OR07` | compiler_option | `MOVE 12345 TO PIC S9(04) BINARY (compiler TRUNC(STD) vs TRUNC(BIN))` | `2345` | `12345` | `2345` | **DISAGREE** |
| `OR08` | comp3_nibble | `COMPUTE on uninitialized/SPACE-filled PIC S9(05) COMP-3 (invalid sign/digit nibbles)` | `S0C7_ABEND` | `+20203\|N` | `+20203\|N` | **DISAGREE** |
| `OR09` | collation | `Alphanumeric comparison: IF 'A' < '1'` | `TRUE` | `FALSE` | `FALSE` | **DISAGREE** |
| `OR10` | zoned_encoding | `Raw byte encoding (REDEFINES PIC X(11)) of -0.12 in PIC S9(09)V99 USAGE DISPLAY` | `0000000001K` | `0000000001r` | `0000000001r` | **DISAGREE** |

## Honest Disagreements & Mitigation Notes

- **`OR07` (compiler_option):** GnuCOBOL -std=ibm sets binary-truncate: no (matching IBM TRUNC(BIN)), keeping 12345; -std=default gives 2345 matching TRUNC(STD). Does not affect CBACT04C/CBTRN02C/CBTRN03C core decimal arithmetic.
- **`OR08` (comp3_nibble):** GnuCOBOL does not raise S0C7 on invalid COMP-3 nibbles (ASCII SPACES 0x202020 silently evaluates as +20203 with no SIZE ERROR). Genuine z/OS oracle risk if uninitialized COMP-3 fields are read.
- **`OR09` (collation):** GnuCOBOL runs in host ASCII where '1' (0x31) precedes 'A' (0x41), evaluating 'A' < '1' as FALSE. Affects mixed alphanumeric key ordering/comparisons unless compiled with an EBCDIC alphabet.
- **`OR10` (zoned_encoding):** GnuCOBOL ASCII zoned decimal encodes trailing -2 as 0x72 ('r'), yielding '0000000001r'. Arithmetic values agree (-0.12), while raw REDEFINES PIC X byte views differ.
