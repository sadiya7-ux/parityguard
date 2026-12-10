       IDENTIFICATION DIVISION.
       PROGRAM-ID. ORACLE_RISK.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-BAL                  PIC S9(09)V99.
       01  WS-RATE                 PIC S9(04)V99.
       01  WS-INT                  PIC S9(09)V99.
       01  WS-INT-RAW REDEFINES WS-INT PIC X(11).
       01  WS-ED                   PIC -9(9).99.
       01  WS-OVF-FLAG             PIC X VALUE 'N'.
       01  WS-BIN4                 PIC S9(04) BINARY.
       01  WS-PK-BAD               PIC S9(05) COMP-3.
       01  WS-PK-BRAW REDEFINES WS-PK-BAD PIC X(03).
       01  WS-PK-RES               PIC S9(05) COMP-3 VALUE 0.
       01  WS-PK-FLAG              PIC X VALUE 'N'.

       PROCEDURE DIVISION.
           MOVE 15.00 TO WS-BAL
           MOVE 6.00 TO WS-RATE
           COMPUTE WS-INT = (WS-BAL * WS-RATE) / 1200
           MOVE WS-INT TO WS-ED
           DISPLAY 'OR01:' WS-ED

           MOVE -15.00 TO WS-BAL
           COMPUTE WS-INT = (WS-BAL * WS-RATE) / 1200
           MOVE WS-INT TO WS-ED
           DISPLAY 'OR02:' WS-ED

           MOVE 15.00 TO WS-BAL
           COMPUTE WS-INT ROUNDED = (WS-BAL * WS-RATE) / 1200
           MOVE WS-INT TO WS-ED
           DISPLAY 'OR03:' WS-ED

           MOVE -15.00 TO WS-BAL
           COMPUTE WS-INT ROUNDED = (WS-BAL * WS-RATE) / 1200
           MOVE WS-INT TO WS-ED
           DISPLAY 'OR04:' WS-ED

           MOVE 740740734.33 TO WS-BAL
           MOVE 2000.00 TO WS-RATE
           COMPUTE WS-INT = (WS-BAL * WS-RATE) / 1200
           MOVE WS-INT TO WS-ED
           DISPLAY 'OR05:' WS-ED

           MOVE 12.34 TO WS-INT
           MOVE 'N' TO WS-OVF-FLAG
           COMPUTE WS-INT = (WS-BAL * WS-RATE) / 1200
               ON SIZE ERROR
                   MOVE 'Y' TO WS-OVF-FLAG
           END-COMPUTE
           MOVE WS-INT TO WS-ED
           DISPLAY 'OR06:' WS-ED '|' WS-OVF-FLAG

           MOVE 12345 TO WS-BIN4
           DISPLAY 'OR07:' WS-BIN4

           MOVE SPACES TO WS-PK-BRAW
           MOVE 'N' TO WS-PK-FLAG
           COMPUTE WS-PK-RES = WS-PK-BAD + 1
               ON SIZE ERROR
                   MOVE 'Y' TO WS-PK-FLAG
           END-COMPUTE
           DISPLAY 'OR08:' WS-PK-RES '|' WS-PK-FLAG

           IF 'A' < '1'
               DISPLAY 'OR09:TRUE'
           ELSE
               DISPLAY 'OR09:FALSE'
           END-IF

           MOVE -0.12 TO WS-INT
           DISPLAY 'OR10:' WS-INT-RAW

           STOP RUN.
