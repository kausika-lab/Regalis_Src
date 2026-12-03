# booking-detail-link kit (3 Dec 2026)

Customer Portal → Notifications → **View booking** opened the 404 page. It now opens the booking's details.

## Cause

Booking notifications (booking confirmed, pay-later reminders, cash received) are stored in `TRN_Notification`
with `ActionLabel = "View booking"` and `ActionRoute = "/bookings/{BookingId}"`. The Notifications page renders that
route as a link. The customer portal only had the `/bookings` route (the My Bookings list), so `/bookings/20333`
matched the catch-all `*` route, which redirects to `/404`.

The booking id in the route was already correct (`ReferenceId` = `BookingId`); only the page was missing.

## Fix (frontend only)

| File | Change |
|---|---|
| `frontend/assets/BookingDetailPage-BD1.js` | New page. Calls `GET /api/bookings/{id}` and shows Booking ID, Workspace type, Booked space (name + code), Booking date (from–to range for multi-day bookings), Time (IST) with duration, Amount with PAID / TO PAY (the same rule as My Bookings), Status. Has a "← My Bookings" link. |
| `frontend/assets/index-DI5X4c9f.js` | Lazy loader `RGbookingDetail` and a `/bookings/:id` route inside the same `BOOKING.VIEW` guard as `/bookings`. |
| `frontend/sw.js` | Precache entry for the new chunk; `index.html` and the index bundle revisions set to `booking-detail-link-1`. |

The notification design, the Notifications page, the My Bookings page and booking behaviour are unchanged.

**Own bookings only:** no backend change is needed. `BookingService.GetBookingAsync` already returns 404 when the
signed-in user is a customer and the booking's `CustomerId` is not theirs. For that error, a non-existent id, or a
non-numeric id, the page shows one "Booking not found" card. It never reveals whether another customer's booking exists.

**All workspace types:** the page shows whatever type and space the API returns and has no per-type code.

## Apply

```
node deploy\booking-detail-link\frontend\apply.mjs <frontend dir>
```

The script is idempotent: a second run reports every step as "already done". It stops without writing a file when an
anchor is missing.

Rollback: restore `index-DI5X4c9f.js` and `sw.js` from the previous deploy and delete `BookingDetailPage-BD1.js`.

## Tests

See `tests/` (bundle test, API checks, headless-Chrome UI checks). Local Dev only.
