-- Rollback for 20261225_booking_number_sequence_resync.sql.
--
-- Putting the counter BACK is what caused the outage, so this is deliberately not automatic:
-- it restores the single value the fix changed on Dev (32) and only if the counter is still
-- exactly where the fix left it (33). Running it re-breaks booking creation.
SET NOCOUNT ON;

UPDATE dbo.MST_NumberSequence
SET    CurrentValue = 32
WHERE  SequenceKey = N'Booking'
  AND  CurrentValue = 33;

SELECT (SELECT CurrentValue FROM dbo.MST_NumberSequence WHERE SequenceKey = N'Booking') AS CounterNow,
       @@ROWCOUNT AS RowsChanged;
