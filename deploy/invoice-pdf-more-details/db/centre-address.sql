/* deploy/invoice-pdf-more-details/db/centre-address.sql
   invoice-pdf-more-details kit (1 Dec 2026): the street address of the RR Nagar centre.

   The user confirmed on 1 Dec 2026 that RR Nagar's address is the company address:
     1164, II Floor, Jawaharlal Nehru Road, BEML Layout 3rd Stage, Rajarajeshwari Nagar,
     Bengaluru, Karnataka 560098

   Changes ONE MST_Location row: the one named 'RR Nagar' (matched by name, not by id), and only
   while its AddressLine1 is empty. All five address fields are set (City 'Bangalore' becomes
   'Bengaluru'). No other location is touched; location "Regalis WorkSpace" is left as it is.

   Visible elsewhere (the whole app reads MST_Location): Admin > Locations, the location picker
   (shows the city), the Virtual Office card on the customer Passes page (shows the address), the
   default delivery address of a NEW purchase order for this location, and the Ship To of the
   tax invoice PDF.

   Prints the old values first: KEEP THAT OUTPUT. Idempotent (the second run changes nothing).
   ASCII only.
   Rollback: centre-address_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i centre-address.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;

SELECT LocationId, LocationName, AddressLine1 AS OldAddressLine1, AddressLine2 AS OldAddressLine2,
       City AS OldCity, State AS OldState, PostalCode AS OldPostalCode
FROM MST_Location WHERE LocationName = N'RR Nagar';

BEGIN TRANSACTION;

UPDATE MST_Location
SET AddressLine1 = N'1164, II Floor, Jawaharlal Nehru Road',
    AddressLine2 = N'BEML Layout 3rd Stage, Rajarajeshwari Nagar',
    City         = N'Bengaluru',
    State        = N'Karnataka',
    PostalCode   = N'560098',
    ModifiedDate = SYSUTCDATETIME()
WHERE LocationName = N'RR Nagar'
  AND LTRIM(RTRIM(ISNULL(AddressLine1, N''))) = N'';
PRINT CONCAT('RR Nagar address set: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT LocationId, LocationName, AddressLine1, AddressLine2, City, State, PostalCode
FROM MST_Location ORDER BY LocationId;
