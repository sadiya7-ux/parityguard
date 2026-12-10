       IDENTIFICATION DIVISION.
       PROGRAM-ID. CBTRN02C_BATCH.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CASES-IN ASSIGN TO CASESIN
                  ORGANIZATION IS LINE SEQUENTIAL
                  FILE STATUS IS CIN-ST.
           SELECT CASES-OUT ASSIGN TO CASESOUT
                  ORGANIZATION IS LINE SEQUENTIAL
                  FILE STATUS IS COUT-ST.
           SELECT DALY-OUT ASSIGN TO DALYTRAN
                  ORGANIZATION IS SEQUENTIAL
                  FILE STATUS IS DL-ST.
           SELECT XREF-OUT ASSIGN TO XREFFILE
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-XR-CARD
                  FILE STATUS IS XR-ST.
           SELECT ACCT-IO ASSIGN TO ACCTFILE
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-AC-ID
                  FILE STATUS IS AC-ST.
           SELECT TCAT-IO ASSIGN TO TCATBALF
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-TC-KEY
                  FILE STATUS IS TC-ST.
           SELECT REJS-IN ASSIGN TO DALYREJS
                  ORGANIZATION IS SEQUENTIAL
                  FILE STATUS IS RJ-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CASES-IN.
       01  IN-REC.
           05 IN-ID                PIC 9(06).
           05 IN-AMT               PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
           05 IN-ORIG-TS           PIC X(26).
           05 IN-CURR-BAL          PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 IN-CRED-LIM          PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 IN-CYC-CRED          PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 IN-CYC-DEB           PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 IN-EXP-DATE          PIC X(10).
           05 IN-CAT-BAL           PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
           05 IN-CARD-EXISTS       PIC X(01).
           05 IN-ACCT-EXISTS       PIC X(01).
           05 IN-TCAT-EXISTS       PIC X(01).
       FD  CASES-OUT.
       01  OUT-REC.
           05 OUT-ID               PIC 9(06).
           05 OUT-REASON           PIC 9(04).
           05 OUT-CURR-BAL         PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 OUT-CYC-CRED         PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 OUT-CYC-DEB          PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
           05 OUT-CAT-BAL          PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
           05 OUT-RC               PIC 9(04).
       FD  DALY-OUT.
       01  O-DL-REC                PIC X(350).
       FD  XREF-OUT.
       01  O-XR-REC.
           05 O-XR-CARD            PIC X(16).
           05 O-XR-FILL            PIC X(34).
       FD  ACCT-IO.
       01  O-AC-REC.
           05 O-AC-ID              PIC 9(11).
           05 O-AC-DATA            PIC X(289).
       FD  TCAT-IO.
       01  O-TC-REC.
           05 O-TC-KEY.
              10 O-TC-ACCT         PIC 9(11).
              10 O-TC-TYPE         PIC X(02).
              10 O-TC-CD           PIC 9(04).
           05 O-TC-DATA            PIC X(33).
       FD  REJS-IN.
       01  I-RJ-REC.
           05 I-RJ-TRAN            PIC X(350).
           05 I-RJ-TRAILER.
              10 I-RJ-CODE         PIC 9(04).
              10 I-RJ-DESC         PIC X(76).

       WORKING-STORAGE SECTION.
       COPY CVTRA06Y.
       COPY CVACT03Y.
       COPY CVACT01Y.
       COPY CVTRA01Y.

       01  WS-STATUSES.
           05 CIN-ST               PIC XX VALUE SPACES.
           05 COUT-ST              PIC XX VALUE SPACES.
           05 DL-ST                PIC XX VALUE SPACES.
           05 XR-ST                PIC XX VALUE SPACES.
           05 AC-ST                PIC XX VALUE SPACES.
           05 TC-ST                PIC XX VALUE SPACES.
           05 RJ-ST                PIC XX VALUE SPACES.

       01  WS-EOF                  PIC X VALUE 'N'.
       01  WS-RJ-EOF               PIC X VALUE 'N'.
       01  WS-COUNT                PIC 9(04) VALUE 0.
       01  WS-IDX                  PIC 9(04) VALUE 0.
       01  WS-RJ-IDX               PIC 9(04) VALUE 0.
       01  WS-ACCT-NUM             PIC 9(11) VALUE 0.
       01  WS-TX-STR.
           05 FILLER               PIC X(10) VALUE 'TX00000000'.
           05 WS-TX-IDX            PIC 9(06).
       01  WS-CARD-STR.
           05 FILLER               PIC X(10) VALUE '4000000000'.
           05 WS-CARD-IDX          PIC 9(06).

       01  WS-TABLE.
           05 WS-ITEM OCCURS 1000 TIMES.
              10 T-ID              PIC 9(06).
              10 T-ACCT-NUM        PIC 9(11).
              10 T-CARD-EX         PIC X(01).
              10 T-ACCT-EX         PIC X(01).
              10 T-TCAT-EX         PIC X(01).
              10 T-REASON          PIC 9(04).
              10 T-CURR-BAL        PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
              10 T-CYC-CRED        PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
              10 T-CYC-DEB         PIC S9(10)V99
                                   SIGN LEADING SEPARATE.
              10 T-CAT-BAL         PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
              10 T-RC              PIC 9(04).

       PROCEDURE DIVISION.
           OPEN INPUT CASES-IN
           OPEN OUTPUT DALY-OUT XREF-OUT ACCT-IO TCAT-IO
           MOVE 0 TO WS-COUNT
           MOVE 'N' TO WS-EOF

           PERFORM UNTIL WS-EOF = 'Y'
               READ CASES-IN
                   AT END
                       MOVE 'Y' TO WS-EOF
                   NOT AT END
                       ADD 1 TO WS-COUNT
                       COMPUTE WS-ACCT-NUM = 10000000000 + WS-COUNT
                       MOVE WS-COUNT TO WS-TX-IDX
                       MOVE WS-COUNT TO WS-CARD-IDX

                       MOVE IN-ID           TO T-ID(WS-COUNT)
                       MOVE WS-ACCT-NUM     TO T-ACCT-NUM(WS-COUNT)
                       MOVE IN-CARD-EXISTS  TO T-CARD-EX(WS-COUNT)
                       MOVE IN-ACCT-EXISTS  TO T-ACCT-EX(WS-COUNT)
                       MOVE IN-TCAT-EXISTS  TO T-TCAT-EX(WS-COUNT)
                       MOVE 0               TO T-REASON(WS-COUNT)
                       MOVE IN-CURR-BAL     TO T-CURR-BAL(WS-COUNT)
                       MOVE IN-CYC-CRED     TO T-CYC-CRED(WS-COUNT)
                       MOVE IN-CYC-DEB      TO T-CYC-DEB(WS-COUNT)
                       MOVE IN-CAT-BAL      TO T-CAT-BAL(WS-COUNT)
                       MOVE 0               TO T-RC(WS-COUNT)

                       INITIALIZE DALYTRAN-RECORD
                       MOVE WS-TX-STR       TO DALYTRAN-ID
                       MOVE '01'            TO DALYTRAN-TYPE-CD
                       MOVE 1001            TO DALYTRAN-CAT-CD
                       MOVE 'POS'           TO DALYTRAN-SOURCE
                       MOVE IN-AMT          TO DALYTRAN-AMT
                       MOVE WS-CARD-STR     TO DALYTRAN-CARD-NUM
                       MOVE IN-ORIG-TS      TO DALYTRAN-ORIG-TS
                       WRITE O-DL-REC FROM DALYTRAN-RECORD

                       IF IN-CARD-EXISTS = 'Y'
                           INITIALIZE CARD-XREF-RECORD
                           MOVE WS-CARD-STR TO XREF-CARD-NUM
                           MOVE WS-COUNT    TO XREF-CUST-ID
                           MOVE WS-ACCT-NUM TO XREF-ACCT-ID
                           WRITE O-XR-REC FROM CARD-XREF-RECORD
                       END-IF

                       IF IN-ACCT-EXISTS = 'Y'
                           INITIALIZE ACCOUNT-RECORD
                           MOVE WS-ACCT-NUM TO ACCT-ID
                           MOVE 'Y'         TO ACCT-ACTIVE-STATUS
                           MOVE IN-CURR-BAL TO ACCT-CURR-BAL
                           MOVE IN-CRED-LIM TO ACCT-CREDIT-LIMIT
                           MOVE IN-EXP-DATE TO ACCT-EXPIRAION-DATE
                           MOVE IN-CYC-CRED TO ACCT-CURR-CYC-CREDIT
                           MOVE IN-CYC-DEB  TO ACCT-CURR-CYC-DEBIT
                           WRITE O-AC-REC FROM ACCOUNT-RECORD
                       END-IF

                       IF IN-TCAT-EXISTS = 'Y'
                           INITIALIZE TRAN-CAT-BAL-RECORD
                           MOVE WS-ACCT-NUM TO TRANCAT-ACCT-ID
                           MOVE '01'        TO TRANCAT-TYPE-CD
                           MOVE 1001        TO TRANCAT-CD
                           MOVE IN-CAT-BAL  TO TRAN-CAT-BAL
                           WRITE O-TC-REC FROM TRAN-CAT-BAL-RECORD
                       END-IF
               END-READ
           END-PERFORM

           CLOSE CASES-IN DALY-OUT XREF-OUT ACCT-IO TCAT-IO

           IF WS-COUNT > 0
               CALL 'CBTRN02C'
               CANCEL 'CBTRN02C'
               MOVE 0 TO RETURN-CODE

               OPEN INPUT REJS-IN
               MOVE 'N' TO WS-RJ-EOF
               PERFORM UNTIL WS-RJ-EOF = 'Y'
                   READ REJS-IN
                       AT END
                           MOVE 'Y' TO WS-RJ-EOF
                       NOT AT END
                           MOVE I-RJ-TRAN(11:6) TO WS-RJ-IDX
                           IF WS-RJ-IDX >= 1 AND WS-RJ-IDX <= WS-COUNT
                               MOVE I-RJ-CODE TO T-REASON(WS-RJ-IDX)
                               MOVE 4         TO T-RC(WS-RJ-IDX)
                           END-IF
                   END-READ
               END-PERFORM
               CLOSE REJS-IN

               OPEN INPUT ACCT-IO TCAT-IO
               PERFORM VARYING WS-IDX FROM 1 BY 1
                       UNTIL WS-IDX > WS-COUNT
                   IF T-ACCT-EX(WS-IDX) = 'Y'
                       MOVE T-ACCT-NUM(WS-IDX) TO O-AC-ID
                       READ ACCT-IO INTO ACCOUNT-RECORD
                           INVALID KEY CONTINUE
                           NOT INVALID KEY
                               MOVE ACCT-CURR-BAL
                                 TO T-CURR-BAL(WS-IDX)
                               MOVE ACCT-CURR-CYC-CREDIT
                                 TO T-CYC-CRED(WS-IDX)
                               MOVE ACCT-CURR-CYC-DEBIT
                                 TO T-CYC-DEB(WS-IDX)
                       END-READ
                   END-IF
                   MOVE T-ACCT-NUM(WS-IDX) TO O-TC-ACCT
                   MOVE '01'               TO O-TC-TYPE
                   MOVE 1001               TO O-TC-CD
                   READ TCAT-IO INTO TRAN-CAT-BAL-RECORD
                       INVALID KEY
                           CONTINUE
                       NOT INVALID KEY
                           MOVE TRAN-CAT-BAL TO T-CAT-BAL(WS-IDX)
                   END-READ
               END-PERFORM
               CLOSE ACCT-IO TCAT-IO
           END-IF

           OPEN OUTPUT CASES-OUT
           PERFORM VARYING WS-IDX FROM 1 BY 1 UNTIL WS-IDX > WS-COUNT
               MOVE T-ID(WS-IDX)       TO OUT-ID
               MOVE T-REASON(WS-IDX)   TO OUT-REASON
               MOVE T-CURR-BAL(WS-IDX) TO OUT-CURR-BAL
               MOVE T-CYC-CRED(WS-IDX) TO OUT-CYC-CRED
               MOVE T-CYC-DEB(WS-IDX)  TO OUT-CYC-DEB
               MOVE T-CAT-BAL(WS-IDX)  TO OUT-CAT-BAL
               MOVE T-RC(WS-IDX)       TO OUT-RC
               WRITE OUT-REC
           END-PERFORM
           CLOSE CASES-OUT
           STOP RUN.
