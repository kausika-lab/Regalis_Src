/* deploy/invoice-pdf-more-details/db/centre-address_Rollback.sql
   Undoes centre-address.sql: puts the RR Nagar address back as it was before.

   The values below are what Dev had on 1 Dec 2026: AddressLine1 NULL, AddressLine2 NULL,
   City 'Bangalore', State 'Karnataka', PostalCode NULL. On a server whose centre-address.sql run
   printed other old values, put those here first.

   The row is put back only while it still holds exactly the address centre-address.sql wrote, so
   an address edited later in Admin > Locations is not undone. Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @OldAddressLine1 nvarchar(200) = NULL;
DECLARE @OldAddressLine2 nvarchar(200) = NULL;
DECLARE @OldCity         nvarchar(100) = N'Bangalore';
DECLARE @OldState        nvarchar(100) = N'Karnataka';
DECLARE @OldPostalCode   nvarchar(20)  = NULL;

BEGIN TRANSACTION;

UPDATE MST_Location
SET AddressLine1 = @OldAddressLine1,
    AddressLine2 = @OldAddressLine2,
    City         = @OldCity,
    State        = @OldState,
    PostalCode   = @OldPostalCode,
    ModifiedDate = SYSUTCDATETIME()
WHERE LocationName = N'RR Nagar'
  AND AddressLine1 = N'1164, II Floor, Jawaharlal Nehru Road'
  AND AddressLine2 = N'BEML Layout 3rd Stage, Rajarajeshwari Nagar'
  AND City = N'Bengaluru'
  AND State = N'Karnataka'
  AND PostalCode = N'560098';
PRINT CONCAT('RR Nagar address restored: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT LocationId, LocationName, AddressLine1, AddressLine2, City, State, PostalCode
FROM MST_Location ORDER BY LocationId;
