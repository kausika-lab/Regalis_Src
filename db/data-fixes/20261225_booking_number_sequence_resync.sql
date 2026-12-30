-- 25 Dec 2026 - POST /api/bookings/monthly (and every other booking path) failed with
--   SqlException: Cannot insert duplicate key row in object 'dbo.TRN_Booking'
--   with unique index 'UX_Booking_Number'. The duplicate key value is (REG-000033).
--
-- Cause, not a code fault: MST_NumberSequence.CurrentValue for 'Booking' had fallen BEHIND
-- the data. The counter read 32 while TRN_Booking already held REG-000033 (BookingId 10036,
-- BookingSource = Pass, written 17 Dec 04:17 - the API log for that window has rotated away,
-- so how the row outlived the counter cannot be reconstructed). The generator hands out
-- CurrentValue + 1 and never looks at the table, so once it is behind EVERY booking attempt
-- collides on the same number. It does not heal itself.
--
-- This re-syncs the counter to the highest REG- number actually present. Idempotent: it only
-- ever moves the counter FORWARD, so a re-run on a healthy database changes nothing, and it
-- can never hand out a number that is already taken.
--
-- Run it on any environment before booking there. Checked 25 Dec on Dev: only 'Booking' was
-- behind; CustomerPass, Payment, WalletTransaction, Ticket, CashSession, MaintenanceWork and
-- InventoryTransaction all matched or led their tables.
SET NOCOUNT ON;

DECLARE @maxInData int = (
    SELECT MAX(TRY_CAST(RIGHT(BookingNumber, 6) AS int))
    FROM dbo.TRN_Booking
    WHERE BookingNumber LIKE N'REG-%'
);
DECLARE @before int = (SELECT CurrentValue FROM dbo.MST_NumberSequence WHERE SequenceKey = N'Booking');

UPDATE dbo.MST_NumberSequence
SET    CurrentValue = @maxInData
WHERE  SequenceKey = N'Booking'
  AND  @maxInData IS NOT NULL
  AND  CurrentValue < @maxInData;

SELECT @before                AS CounterBefore,
       @maxInData             AS MaxInData,
       (SELECT CurrentValue FROM dbo.MST_NumberSequence WHERE SequenceKey = N'Booking') AS CounterAfter,
       @@ROWCOUNT             AS RowsChanged;
