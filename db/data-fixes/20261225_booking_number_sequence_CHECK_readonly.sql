-- READ-ONLY. Changes nothing. Run this on UAT and on PRODUCTION before anyone books there.
--
-- On 25 Dec the Dev database could not create ANY booking: MST_NumberSequence.CurrentValue
-- for 'Booking' had fallen behind TRN_Booking, so the generator kept handing out a number
-- that already existed and every attempt died on the UX_Booking_Number unique index.
-- The same drift would do the same thing on any environment, and it does not heal itself.
--
-- Verdict column:
--   'ok'     - the counter leads or matches the data; nothing to do.
--   'BEHIND' - the next booking WILL fail. Run
--              db\data-fixes\20261225_booking_number_sequence_resync.sql on that database.
SET NOCOUNT ON;

SELECT  s.SequenceKey,
        s.Prefix,
        s.CurrentValue                                   AS Counter,
        d.MaxInData,
        CASE WHEN d.MaxInData > s.CurrentValue
             THEN 'BEHIND - next booking will fail'
             ELSE 'ok' END                               AS Verdict
FROM    dbo.MST_NumberSequence s
CROSS APPLY (
        SELECT MAX(TRY_CAST(RIGHT(b.BookingNumber, 6) AS int)) AS MaxInData
        FROM   dbo.TRN_Booking b
        WHERE  b.BookingNumber LIKE s.Prefix + N'%'
) d
WHERE   s.SequenceKey = N'Booking';
