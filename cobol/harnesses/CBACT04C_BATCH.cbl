       IDENTIFICATION DIVISION.
       PROGRAM-ID. CBACT04C_BATCH.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CASES-IN ASSIGN TO CASESIN
                  ORGANIZATION IS LINE SEQUENTIAL
                  FILE STATUS IS CIN-ST.
           SELECT CASES-OUT ASSIGN TO CASESOUT
                  ORGANIZATION IS LINE SEQUENTIAL
                  FILE STATUS IS COUT-ST.
           SELECT TCATBAL-OUT ASSIGN TO TCATBALF
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS SEQUENTIAL
                  RECORD KEY IS O-TC-KEY
                  FILE STATUS IS TC-ST.
           SELECT XREF-OUT ASSIGN TO XREFFILE
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-XR-CARD
                  ALTERNATE RECORD KEY IS O-XR-ACCT
                  FILE STATUS IS XR-ST.
           SELECT DISCGRP-OUT ASSIGN TO DISCGRP
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-DG-KEY
                  FILE STATUS IS DG-ST.
           SELECT ACCT-OUT ASSIGN TO ACCTFILE
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-AC-ID
                  FILE STATUS IS AC-ST.
           SELECT TRANSACT-IN ASSIGN TO TRANSACT
                  ORGANIZATION IS SEQUENTIAL
                  ACCESS MODE IS SEQUENTIAL
                  FILE STATUS IS TR-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CASES-IN.
       01  IN-REC.
           05 IN-ID                PIC 9(06).
           05 IN-BAL               PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
           05 IN-RATE              PIC S9(04)V99
                                   SIGN LEADING SEPARATE.
       FD  CASES-OUT.
       01  OUT-REC.
           05 OUT-ID               PIC 9(06).
           05 OUT-INT              PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
       FD  TCATBAL-OUT.
       01  O-TC-REC.
           05 O-TC-KEY.
              10 O-TC-ACCT         PIC 9(11).
              10 O-TC-TYPE         PIC X(02).
              10 O-TC-CD           PIC 9(04).
           05 O-TC-DATA            PIC X(33).
       FD  XREF-OUT.
       01  O-XR-REC.
           05 O-XR-CARD            PIC X(16).
           05 O-XR-CUST            PIC 9(09).
           05 O-XR-ACCT            PIC 9(11).
           05 O-XR-FILL            PIC X(14).
       FD  DISCGRP-OUT.
       01  O-DG-REC.
           05 O-DG-KEY.
              10 O-DG-GRP          PIC X(10).
              10 O-DG-TYPE         PIC X(02).
              10 O-DG-CD           PIC 9(04).
           05 O-DG-DATA            PIC X(34).
       FD  ACCT-OUT.
       01  O-AC-REC.
           05 O-AC-ID              PIC 9(11).
           05 O-AC-DATA            PIC X(289).
       FD  TRANSACT-IN.
       01  I-TR-REC.
           05 I-TR-ID              PIC X(16).
           05 I-TR-DATA            PIC X(334).

       WORKING-STORAGE SECTION.
       COPY CVTRA01Y.
       COPY CVACT03Y.
       COPY CVTRA02Y.
       COPY CVACT01Y.
       COPY CVTRA05Y.

       01  WS-STATUSES.
           05 CIN-ST               PIC XX VALUE SPACES.
           05 COUT-ST              PIC XX VALUE SPACES.
           05 TC-ST                PIC XX VALUE SPACES.
           05 XR-ST                PIC XX VALUE SPACES.
           05 DG-ST                PIC XX VALUE SPACES.
           05 AC-ST                PIC XX VALUE SPACES.
           05 TR-ST                PIC XX VALUE SPACES.

       01  WS-EOF                  PIC X VALUE 'N'.
       01  WS-TR-EOF               PIC X VALUE 'N'.
       01  WS-COUNT                PIC 9(04) VALUE 0.
       01  WS-IDX                  PIC 9(04) VALUE 0.
       01  WS-TX-IDX               PIC 9(04) VALUE 0.
       01  WS-ACCT-NUM             PIC 9(11) VALUE 0.
       01  WS-GRP-STR.
           05 FILLER               PIC X(03) VALUE 'GRP'.
           05 WS-GRP-IDX           PIC 9(07).
       01  WS-CARD-STR.
           05 FILLER               PIC X(10) VALUE '4000000000'.
           05 WS-CARD-IDX          PIC 9(06).

       01  WS-TABLE.
           05 WS-ITEM OCCURS 1000 TIMES.
              10 T-ID              PIC 9(06).
              10 T-INT             PIC S9(09)V99
                                   SIGN LEADING SEPARATE.

       01  EXTERNAL-PARMS.
           05 PARM-LENGTH          PIC S9(04) COMP VALUE 10.
           05 PARM-DATE            PIC X(10) VALUE '2026-12-07'.

       PROCEDURE DIVISION.
           OPEN INPUT CASES-IN
           OPEN OUTPUT TCATBAL-OUT XREF-OUT DISCGRP-OUT ACCT-OUT
           MOVE 0 TO WS-COUNT
           MOVE 'N' TO WS-EOF

           PERFORM UNTIL WS-EOF = 'Y'
               READ CASES-IN
                   AT END
                       MOVE 'Y' TO WS-EOF
                   NOT AT END
                       ADD 1 TO WS-COUNT
                       MOVE IN-ID TO T-ID(WS-COUNT)
                       MOVE 0 TO T-INT(WS-COUNT)
                       COMPUTE WS-ACCT-NUM = 10000000000 + WS-COUNT
                       MOVE WS-COUNT TO WS-GRP-IDX
                       MOVE WS-COUNT TO WS-CARD-IDX

                       INITIALIZE TRAN-CAT-BAL-RECORD
                       MOVE WS-ACCT-NUM TO TRANCAT-ACCT-ID
                       MOVE '01'        TO TRANCAT-TYPE-CD
                       MOVE 1001        TO TRANCAT-CD
                       MOVE IN-BAL      TO TRAN-CAT-BAL
                       WRITE O-TC-REC FROM TRAN-CAT-BAL-RECORD

                       INITIALIZE CARD-XREF-RECORD
                       MOVE WS-CARD-STR TO XREF-CARD-NUM
                       MOVE WS-COUNT    TO XREF-CUST-ID
                       MOVE WS-ACCT-NUM TO XREF-ACCT-ID
                       WRITE O-XR-REC FROM CARD-XREF-RECORD

                       INITIALIZE DIS-GROUP-RECORD
                       MOVE WS-GRP-STR  TO DIS-ACCT-GROUP-ID
                       MOVE '01'        TO DIS-TRAN-TYPE-CD
                       MOVE 1001        TO DIS-TRAN-CAT-CD
                       MOVE IN-RATE     TO DIS-INT-RATE
                       WRITE O-DG-REC FROM DIS-GROUP-RECORD

                       INITIALIZE ACCOUNT-RECORD
                       MOVE WS-ACCT-NUM TO ACCT-ID
                       MOVE 'Y'         TO ACCT-ACTIVE-STATUS
                       MOVE 0           TO ACCT-CURR-BAL
                       MOVE WS-GRP-STR  TO ACCT-GROUP-ID
                       WRITE O-AC-REC FROM ACCOUNT-RECORD
               END-READ
           END-PERFORM

           CLOSE CASES-IN TCATBAL-OUT XREF-OUT DISCGRP-OUT ACCT-OUT

           IF WS-COUNT > 0
               CALL 'CBACT04C' USING EXTERNAL-PARMS
               CANCEL 'CBACT04C'

               OPEN INPUT TRANSACT-IN
               MOVE 'N' TO WS-TR-EOF
               PERFORM UNTIL WS-TR-EOF = 'Y'
                   READ TRANSACT-IN INTO TRAN-RECORD
                       AT END
                           MOVE 'Y' TO WS-TR-EOF
                       NOT AT END
                           MOVE TRAN-CARD-NUM(11:6) TO WS-TX-IDX
                           IF WS-TX-IDX >= 1 AND WS-TX-IDX <= WS-COUNT
                               MOVE TRAN-AMT TO T-INT(WS-TX-IDX)
                           END-IF
                   END-READ
               END-PERFORM
               CLOSE TRANSACT-IN
           END-IF

           OPEN OUTPUT CASES-OUT
           PERFORM VARYING WS-IDX FROM 1 BY 1 UNTIL WS-IDX > WS-COUNT
               MOVE T-ID(WS-IDX)  TO OUT-ID
               MOVE T-INT(WS-IDX) TO OUT-INT
               WRITE OUT-REC
           END-PERFORM
           CLOSE CASES-OUT
           STOP RUN.
