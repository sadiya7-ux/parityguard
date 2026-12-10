       IDENTIFICATION DIVISION.
       PROGRAM-ID. CBTRN03C_BATCH.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CASES-IN ASSIGN TO CASESIN
                  ORGANIZATION IS LINE SEQUENTIAL
                  FILE STATUS IS CIN-ST.
           SELECT CASES-OUT ASSIGN TO CASESOUT
                  ORGANIZATION IS LINE SEQUENTIAL
                  FILE STATUS IS COUT-ST.
           SELECT XREF-OUT ASSIGN TO CARDXREF
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-XR-CARD
                  FILE STATUS IS XR-ST.
           SELECT TYPE-OUT ASSIGN TO TRANTYPE
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-TP-CD
                  FILE STATUS IS TP-ST.
           SELECT CAT-OUT ASSIGN TO TRANCATG
                  ORGANIZATION IS INDEXED
                  ACCESS MODE IS RANDOM
                  RECORD KEY IS O-CT-KEY
                  FILE STATUS IS CT-ST.
           SELECT TRAN-OUT ASSIGN TO TRANFILE
                  ORGANIZATION IS SEQUENTIAL
                  FILE STATUS IS TR-ST.
           SELECT DATE-OUT ASSIGN TO DATEPARM
                  ORGANIZATION IS SEQUENTIAL
                  FILE STATUS IS DT-ST.
           SELECT REPT-IN ASSIGN TO TRANREPT
                  ORGANIZATION IS SEQUENTIAL
                  FILE STATUS IS RP-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CASES-IN.
       01  IN-REC.
           05 IN-ID                PIC 9(06).
           05 IN-START-DATE        PIC X(10).
           05 IN-END-DATE          PIC X(10).
           05 IN-AMT-1             PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
           05 IN-TS-1              PIC X(26).
           05 IN-CARD-1            PIC X(16).
           05 IN-AMT-2             PIC S9(09)V99
                                   SIGN LEADING SEPARATE.
           05 IN-TS-2              PIC X(26).
           05 IN-CARD-2            PIC X(16).
       FD  CASES-OUT.
       01  OUT-REC.
           05 OUT-ID               PIC 9(06).
           05 OUT-TAG              PIC X(04).
           05 OUT-LINE             PIC X(133).
       FD  XREF-OUT.
       01  O-XR-REC.
           05 O-XR-CARD            PIC X(16).
           05 O-XR-FILL            PIC X(34).
       FD  TYPE-OUT.
       01  O-TP-REC.
           05 O-TP-CD              PIC X(02).
           05 O-TP-FILL            PIC X(58).
       FD  CAT-OUT.
       01  O-CT-REC.
           05 O-CT-KEY.
              10 O-CT-TP           PIC X(02).
              10 O-CT-CD           PIC 9(04).
           05 O-CT-FILL            PIC X(54).
       FD  TRAN-OUT.
       01  O-TR-REC                PIC X(350).
       FD  DATE-OUT.
       01  O-DT-REC                PIC X(80).
       FD  REPT-IN.
       01  I-RP-REC                PIC X(133).

       WORKING-STORAGE SECTION.
       COPY CVACT03Y.
       COPY CVTRA03Y.
       COPY CVTRA04Y.
       COPY CVTRA05Y.

       01  WS-STATUSES.
           05 CIN-ST               PIC XX VALUE SPACES.
           05 COUT-ST              PIC XX VALUE SPACES.
           05 XR-ST                PIC XX VALUE SPACES.
           05 TP-ST                PIC XX VALUE SPACES.
           05 CT-ST                PIC XX VALUE SPACES.
           05 TR-ST                PIC XX VALUE SPACES.
           05 DT-ST                PIC XX VALUE SPACES.
           05 RP-ST                PIC XX VALUE SPACES.

       01  WS-EOF                  PIC X VALUE 'N'.
       01  WS-RP-EOF               PIC X VALUE 'N'.
       01  WS-DATE-REC.
           05 WS-DR-START          PIC X(10).
           05 FILLER               PIC X(01) VALUE SPACE.
           05 WS-DR-END            PIC X(10).
           05 FILLER               PIC X(59) VALUE SPACES.

       PROCEDURE DIVISION.
           OPEN OUTPUT XREF-OUT TYPE-OUT CAT-OUT
           INITIALIZE CARD-XREF-RECORD TRAN-TYPE-RECORD TRAN-CAT-RECORD
           MOVE '4000123456789012' TO XREF-CARD-NUM
           MOVE 1                  TO XREF-CUST-ID
           MOVE 10000000001        TO XREF-ACCT-ID
           WRITE O-XR-REC FROM CARD-XREF-RECORD
           MOVE '4000123456789099' TO XREF-CARD-NUM
           MOVE 2                  TO XREF-CUST-ID
           MOVE 10000000002        TO XREF-ACCT-ID
           WRITE O-XR-REC FROM CARD-XREF-RECORD
           MOVE '01'               TO TRAN-TYPE
           MOVE 'Purchase'         TO TRAN-TYPE-DESC
           WRITE O-TP-REC FROM TRAN-TYPE-RECORD
           MOVE '01'               TO TRAN-TYPE-CD OF TRAN-CAT-RECORD
           MOVE 1001               TO TRAN-CAT-CD OF TRAN-CAT-RECORD
           MOVE 'Retail'           TO TRAN-CAT-TYPE-DESC
           WRITE O-CT-REC FROM TRAN-CAT-RECORD
           CLOSE XREF-OUT TYPE-OUT CAT-OUT

           OPEN INPUT CASES-IN
           OPEN OUTPUT CASES-OUT
           MOVE 'N' TO WS-EOF

           PERFORM UNTIL WS-EOF = 'Y'
               READ CASES-IN
                   AT END
                       MOVE 'Y' TO WS-EOF
                   NOT AT END
                       OPEN OUTPUT TRAN-OUT DATE-OUT
                       INITIALIZE TRAN-RECORD
                       MOVE 'TX00000000000001' TO TRAN-ID
                       MOVE '01' TO TRAN-TYPE-CD OF TRAN-RECORD
                       MOVE 1001 TO TRAN-CAT-CD OF TRAN-RECORD
                       MOVE 'POS' TO TRAN-SOURCE
                       MOVE IN-AMT-1 TO TRAN-AMT
                       MOVE IN-CARD-1 TO TRAN-CARD-NUM
                       MOVE IN-TS-1 TO TRAN-ORIG-TS
                       MOVE IN-TS-1 TO TRAN-PROC-TS
                       WRITE O-TR-REC FROM TRAN-RECORD

                       MOVE 'TX00000000000002' TO TRAN-ID
                       MOVE IN-AMT-2 TO TRAN-AMT
                       MOVE IN-CARD-2 TO TRAN-CARD-NUM
                       MOVE IN-TS-2 TO TRAN-ORIG-TS
                       MOVE IN-TS-2 TO TRAN-PROC-TS
                       WRITE O-TR-REC FROM TRAN-RECORD

                       MOVE IN-START-DATE TO WS-DR-START
                       MOVE IN-END-DATE   TO WS-DR-END
                       WRITE O-DT-REC FROM WS-DATE-REC
                       CLOSE TRAN-OUT DATE-OUT

                       CALL 'CBTRN03C'
                       CANCEL 'CBTRN03C'

                       OPEN INPUT REPT-IN
                       MOVE 'N' TO WS-RP-EOF
                       PERFORM UNTIL WS-RP-EOF = 'Y'
                           READ REPT-IN
                               AT END
                                   MOVE 'Y' TO WS-RP-EOF
                               NOT AT END
                                   MOVE IN-ID    TO OUT-ID
                                   MOVE 'LINE'   TO OUT-TAG
                                   MOVE I-RP-REC TO OUT-LINE
                                   WRITE OUT-REC
                           END-READ
                       END-PERFORM
                       CLOSE REPT-IN
                       MOVE IN-ID  TO OUT-ID
                       MOVE 'END ' TO OUT-TAG
                       MOVE SPACES TO OUT-LINE
                       WRITE OUT-REC
               END-READ
           END-PERFORM

           CLOSE CASES-IN CASES-OUT
           STOP RUN.
