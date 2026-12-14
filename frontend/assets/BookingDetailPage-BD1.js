/**
 * Customer Portal: booking details page, /bookings/:id (booking-detail-link kit, 3 Dec 2026).
 *
 * Why: booking notifications ("Booking confirmed", pay-later reminders, cash received) carry
 * ActionRoute "/bookings/{bookingId}" and the "View booking" link follows it, but the portal only had
 * "/bookings" (the list), so the link fell through to the "*" route and showed the 404 page.
 *
 * Data: GET /api/bookings/{id} (BOOKING.VIEW). The API already returns 404 when a customer asks for a
 * booking that is not theirs (BookingService.GetBookingAsync checks CustomerId == current user), so a
 * customer can only ever see their own booking here. Any error shows the same "not found" card, so the
 * page never tells a customer whether someone else's booking id exists.
 *
 * Works for every workspace type (desk, cabin, meeting room, virtual office...): it shows the type name
 * and space the API returns and does not branch on type. A booking that spans several days shows a
 * from-to date range.
 */
import { a as useToast, r as React, A as ApiClientError, j as e, Y as useParams, g as Link, G as Spinner } from "./index-DI5X4c9f.js";
import { b as bookingsApi } from "./bookings-DrKATIWm.js";
import { B as Badge } from "./Badge-BU5iAxex.js";
import { C as Card } from "./Card-CNXipofE.js";
import { P as PageHeader } from "./PageHeader-Y96MMVry.js";
import { B as STATUS_LABEL, a as STATUS_TONE } from "./bookings-CeZsOhV5.js";
import { b as money, a as timeIst, c as dateIst } from "./formatters-DFe5xCRi.js";
import { VisitorAttendeeLink } from "./VisitorPages-VS1.js"; // visitors kit

const muted = { color: "var(--text-muted)", fontSize: "var(--font-size-xs)" };

function Row({ label, children, testId }) {
  return e.jsxs("div", {
    className: "rg-bd-row",
    style: { display: "flex", justifyContent: "space-between", gap: 16, padding: "10px 0", borderBottom: "1px solid var(--border-subtle, rgba(127,127,127,.18))", flexWrap: "wrap" },
    children: [
      e.jsx("div", { style: { color: "var(--text-secondary)", fontSize: "var(--font-size-sm)" }, children: label }),
      e.jsx("div", { "data-testid": testId, style: { fontWeight: 600, textAlign: "right" }, children }),
    ],
  });
}

function duration(min, months) {
  // Monthly bookings span weeks: "733 hours" means nothing to a customer, so show months or days instead.
  if (months && months > 0) return `${months} month${months === 1 ? "" : "s"}`;
  if (!min || min <= 0) return null;
  if (min >= 1440) { const d = Math.round(min / 1440); return `${d} day${d === 1 ? "" : "s"}`; }
  const h = Math.floor(min / 60), m = min % 60;
  return [h ? `${h} hour${h === 1 ? "" : "s"}` : "", m ? `${m} min` : ""].filter(Boolean).join(" ");
}

function BackLink() {
  return e.jsx(Link, { to: "/bookings", className: "btn btn--ghost btn--sm", "data-testid": "booking-detail-back", children: "← My Bookings" });
}

function BookingDetailPage() {
  const toast = useToast();
  const { id } = useParams();
  const bookingId = /^\d+$/.test(id ?? "") ? Number(id) : null;
  const [booking, setBooking] = React.useState(null);
  const [state, setState] = React.useState(bookingId === null ? "missing" : "loading");

  React.useEffect(() => {
    if (bookingId === null) { setState("missing"); return; }
    let live = true;
    setState("loading");
    bookingsApi.get(bookingId)
      .then((b) => { if (live) { setBooking(b); setState("ok"); } })
      .catch((err) => {
        if (!live) return;
        const status = err instanceof ApiClientError ? err.status : undefined;
        // 403/404: not this customer's booking, or no such booking. Same message for both.
        if (status === 404 || status === 403 || status === 400) setState("missing");
        else { setState("error"); toast.error(err instanceof ApiClientError ? err.message : "Failed to load the booking."); }
      });
    return () => { live = false; };
  }, [bookingId]);

  if (state === "loading") {
    return e.jsxs(e.Fragment, { children: [
      e.jsx(PageHeader, { title: "Booking details", actions: e.jsx(BackLink, {}) }),
      e.jsx(Card, { children: e.jsx(Spinner, { center: !0, label: "Loading booking" }) }),
    ] });
  }

  if (state !== "ok" || !booking) {
    return e.jsxs(e.Fragment, { children: [
      e.jsx(PageHeader, { title: "Booking details", actions: e.jsx(BackLink, {}) }),
      e.jsx(Card, { children: e.jsxs("div", { "data-testid": "booking-detail-missing", style: { padding: "12px 0" }, children: [
        e.jsx("div", { style: { fontWeight: 600, marginBottom: 6 }, children: state === "error" ? "We couldn't load this booking." : "Booking not found" }),
        e.jsx("div", { style: { color: "var(--text-secondary)", fontSize: "var(--font-size-sm)" }, children: state === "error"
          ? "Please try again in a moment, or open it from My Bookings."
          : "This booking doesn't exist or isn't linked to your account. Your bookings are listed under My Bookings." }),
      ] }) }),
    ] });
  }

  const b = booking;
  const sameDay = dateIst(b.startUtc) === dateIst(b.endUtc);
  const due = Math.max(0, b.totalAmount - (b.amountPaid ?? 0));
  // Same PAID / TO PAY rule as the My Bookings list (customer-ux kit).
  const pay = b.status === 5 || b.status === 6 ? null : b.isPayLater ? (due > 0 ? "due" : "paid") : b.status === 1 ? "due" : "paid";
  const dur = duration(b.durationMinutes, b.billingMonths);

  return e.jsxs(e.Fragment, { children: [
    e.jsx(PageHeader, { title: `Booking ${b.bookingNumber}`, description: "Details of your workspace booking.", actions: e.jsx(BackLink, {}) }),
    e.jsx(Card, { children: e.jsxs("div", { "data-testid": "booking-detail", "data-booking-id": b.bookingId, children: [
      e.jsx(Row, { label: "Booking ID", testId: "bd-number", children: b.bookingNumber }),
      e.jsx(Row, { label: "Workspace type", testId: "bd-type", children: b.workspaceTypeName || "—" }),
      e.jsx(Row, { label: "Booked space", testId: "bd-space", children: e.jsxs("span", { children: [b.workspaceName, b.workspaceCode ? e.jsxs("span", { style: { ...muted, fontWeight: 400 }, children: [" (", b.workspaceCode, ")"] }) : null] }) }),
      e.jsx(Row, { label: "Booking date", testId: "bd-date", children: sameDay ? dateIst(b.startUtc) : `${dateIst(b.startUtc)} – ${dateIst(b.endUtc)}` }),
      e.jsx(Row, { label: "Time", testId: "bd-time", children: e.jsxs("span", { children: [
        `${timeIst(b.startUtc)} – ${timeIst(b.endUtc)} IST`,
        dur ? e.jsx("div", { style: { ...muted, fontWeight: 400 }, children: dur }) : null,
      ] }) }),
      e.jsx(Row, { label: "Amount", testId: "bd-amount", children: e.jsxs("span", { children: [
        e.jsx("span", { className: "rg-price", children: money(b.totalAmount) }),
        pay === "paid" ? e.jsxs("span", { children: [" ", e.jsx("span", { className: "pay-tag pay-tag--paid", children: "PAID" })] })
          : pay === "due" ? e.jsxs("span", { children: [" ", e.jsx("span", { className: "pay-tag pay-tag--due", children: "TO PAY" })] }) : null,
        pay === "due" && b.isPayLater ? e.jsx("div", { style: { color: "var(--color-warning)", fontSize: "var(--font-size-xs)", fontWeight: 600, marginTop: 2 }, children: money(due) + " due at the front desk" }) : null,
      ] }) }),
      e.jsx(Row, { label: "Status", testId: "bd-status", children: e.jsx(Badge, { tone: STATUS_TONE[b.status] ?? "neutral", children: STATUS_LABEL[b.status] ?? "—" }) }),
      e.jsx(VisitorAttendeeLink, { bookingId: b.bookingId }),
    ] }) }),
  ] });
}

export { BookingDetailPage };
