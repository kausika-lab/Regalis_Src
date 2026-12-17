using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Passes;
using Regalis.Domain.Booking;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services;

/// <summary>
/// Gives a day pass a real desk.
/// </summary>
/// <remarks>
/// <para>
/// Before this, buying a pass wrote one row to <c>TRN_CustomerPass</c> and nothing else.
/// That table has no <c>WorkspaceId</c>, and no booking was created, so the desk a pass
/// holder was going to sit at still read as free everywhere: Book Workspace offered it,
/// the booking engine let somebody else take it, and occupancy reports never saw it.
/// </para>
/// <para>
/// The fix is not a new kind of reservation. It is the existing one: the pass now writes
/// a <c>TRN_Booking</c> row with <c>BookingSource = Pass</c> and <c>CustomerPassId</c>
/// set - two columns that have existed since the first migration and were NULL in every
/// row in the database. Everything that already understands bookings (availability, the
/// calendar, occupancy, the conflict rule and its range locks) then understands passes,
/// with no second code path to keep in step.
/// </para>
/// <para>
/// <b>The booking carries no money.</b> Amounts are zero and <c>PaymentStatus</c> follows
/// the pass, because the pass holds the invoice and the payment. A booking priced at its
/// own rate would double-count the sale in every revenue report.
/// </para>
/// </remarks>
public sealed class PassDeskService : IPassDeskService
{
    private readonly RegalisDbContext _db;
    private readonly IBookingNumberGenerator _numbers;
    private readonly ICurrentUser _currentUser;

    public PassDeskService(RegalisDbContext db, IBookingNumberGenerator numbers, ICurrentUser currentUser)
    {
        _db = db;
        _numbers = numbers;
        _currentUser = currentUser;
    }

    public async Task<IReadOnlyList<PassDeskOptionDto>> GetDeskOptionsAsync(
        int locationId,
        int passPlanId,
        DateOnly startDate,
        CancellationToken cancellationToken = default)
    {
        var plan = await _db.PassPlans
            .AsNoTracking()
            .FirstOrDefaultAsync(p => p.PassPlanId == passPlanId && !p.IsDeleted, cancellationToken)
            ?? throw new NotFoundException("PassPlan", passPlanId);

        /* Only a day pass sits at a desk. A monthly membership or a Virtual Office
           buys an address or a term, and gets no picker. */
        if (plan.PassType != PassType.DayPass)
        {
            return Array.Empty<PassDeskOptionDto>();
        }

        var (startUtc, endUtc) = WindowFor(startDate, plan.ValidityDays);
        var deskTypeId = await DeskTypeIdAsync(cancellationToken);

        var desks = await _db.Workspaces
            .AsNoTracking()
            .Where(w => w.LocationId == locationId
                        && w.WorkspaceTypeId == deskTypeId
                        && !w.IsDeleted
                        && w.IsActive
                        && w.IsBookable
                        && w.Status != WorkspaceStatus.Maintenance
                        && w.Status != WorkspaceStatus.Disabled)
            .OrderBy(w => w.WorkspaceCode)
            .Select(w => new { w.WorkspaceId, w.WorkspaceCode, w.WorkspaceName, w.FloorNumber, w.PricePerMonth })
            .ToListAsync(cancellationToken);

        var ids = desks.Select(d => d.WorkspaceId).ToList();

        var booked = await _db.Bookings
            .AsNoTracking()
            .Where(b => ids.Contains(b.WorkspaceId)
                        && !b.IsDeleted
                        && (b.Status == BookingStatus.Pending
                            || b.Status == BookingStatus.Confirmed
                            || b.Status == BookingStatus.CheckedIn)
                        && b.StartUtc < endUtc
                        && startUtc < b.EndUtc)
            .Select(b => b.WorkspaceId)
            .Distinct()
            .ToListAsync(cancellationToken);

        var blocked = await _db.WorkspaceBlocks
            .AsNoTracking()
            .Where(x => ids.Contains(x.WorkspaceId)
                        && !x.IsDeleted
                        && x.IsActive
                        && x.StartUtc < endUtc
                        && startUtc < x.EndUtc)
            .Select(x => x.WorkspaceId)
            .Distinct()
            .ToListAsync(cancellationToken);

        return desks.Select(d => new PassDeskOptionDto
        {
            WorkspaceId = d.WorkspaceId,
            WorkspaceCode = d.WorkspaceCode,
            WorkspaceName = d.WorkspaceName,
            FloorNumber = d.FloorNumber,
            /* A hot desk has no monthly price because it is not anybody's desk: it is
               walk-in seating, first come first served, so a pass cannot hold one. The
               monthly view in Book Workspace draws the same line from the same column.
               Walk-in desks stay on the list, greyed, so the buyer can see the branch has
               them and why they are not on offer here. */
            IsAvailable = d.PricePerMonth != null
                          && !booked.Contains(d.WorkspaceId)
                          && !blocked.Contains(d.WorkspaceId),
            UnavailableReason = d.PricePerMonth == null ? "WalkIn"
                : booked.Contains(d.WorkspaceId) ? "Booked"
                : blocked.Contains(d.WorkspaceId) ? "Blocked"
                : null,
        }).ToList();
    }

    public async Task<long> HoldDeskAsync(
        long customerPassId,
        int workspaceId,
        bool paidInFull,
        CancellationToken cancellationToken = default)
    {
        var pass = await _db.CustomerPasses
            .FirstOrDefaultAsync(p => p.CustomerPassId == customerPassId && !p.IsDeleted, cancellationToken)
            ?? throw new NotFoundException("CustomerPass", customerPassId);

        var workspace = await _db.Workspaces
            .FirstOrDefaultAsync(w => w.WorkspaceId == workspaceId && !w.IsDeleted, cancellationToken)
            ?? throw new NotFoundException("Workspace", workspaceId);

        if (workspace.LocationId != pass.LocationId)
        {
            throw new BusinessRuleException(
                "That desk is at another branch. Pick one at the branch the pass is for.",
                "WORKSPACE_WRONG_LOCATION");
        }

        if (!workspace.IsActive || !workspace.IsBookable
            || workspace.Status == WorkspaceStatus.Maintenance
            || workspace.Status == WorkspaceStatus.Disabled)
        {
            throw new BusinessRuleException("That desk is not available to book.", "WORKSPACE_NOT_BOOKABLE");
        }

        /* See GetDeskOptionsAsync: walk-in seating is not held by anybody. Checked here
           too, not only when the list is drawn, because the workspace id arrives from the
           client and a greyed card in the browser is not a rule. */
        if (workspace.PricePerMonth is null)
        {
            throw new BusinessRuleException(
                "That is a hot desk - walk-in seating that nobody holds. Pick a dedicated desk.",
                "WORKSPACE_WALK_IN_ONLY");
        }

        var startUtc = IstClock.ToUtc(DateOnly.FromDateTime(pass.ValidFrom).ToDateTime(TimeOnly.MinValue));
        var endUtc = IstClock.ToUtc(DateOnly.FromDateTime(pass.ValidTo).ToDateTime(TimeOnly.MinValue)).AddDays(1);

        /* The same range-locked count the booking engine uses, so a desk cannot be won
           twice by two buyers paying at the same moment. Called inside the purchase
           transaction; the locks are held until it commits. */
        var conflicts = await CountConflictsWithRangeLocksAsync(workspaceId, startUtc, endUtc, cancellationToken);
        if (conflicts > 0)
        {
            throw new BusinessRuleException(
                "That desk was taken a moment ago. Pick another one.",
                "WORKSPACE_NOT_AVAILABLE");
        }

        var booking = new Booking
        {
            BookingNumber = await _numbers.NextAsync(cancellationToken),
            CustomerId = pass.CustomerId,
            LocationId = pass.LocationId,
            WorkspaceId = workspaceId,
            WorkspaceTypeId = workspace.WorkspaceTypeId,
            BookingDate = DateOnly.FromDateTime(pass.ValidFrom),
            StartUtc = startUtc,
            EndUtc = endUtc,
            DurationMinutes = (int)(endUtc - startUtc).TotalMinutes,

            /* Paid for by the pass. See the class remarks. */
            BaseAmount = 0m,
            DiscountAmount = 0m,
            TaxAmount = 0m,
            TotalAmount = 0m,
            AmountPaid = 0m,

            Status = BookingStatus.Confirmed,
            PaymentStatus = paidInFull ? PaymentStatus.Success : PaymentStatus.Pending,
            BookingSource = BookingSource.Pass,
            CustomerPassId = pass.CustomerPassId,
            IsPayLater = !paidInFull,
            Notes = $"Desk held by pass {pass.PassNumber}.",
            CreatedByUserId = _currentUser.UserId ?? pass.CustomerId,
            CreatedDate = DateTime.UtcNow,
            IsActive = true,
            IsDeleted = false,
        };

        _db.Bookings.Add(booking);
        await _db.SaveChangesAsync(cancellationToken);
        return booking.BookingId;
    }

    public async Task ReleaseDeskAsync(
        long customerPassId,
        string reason,
        CancellationToken cancellationToken = default)
    {
        var bookings = await _db.Bookings
            .Where(b => b.CustomerPassId == customerPassId
                        && !b.IsDeleted
                        && (b.Status == BookingStatus.Pending
                            || b.Status == BookingStatus.Confirmed
                            || b.Status == BookingStatus.CheckedIn))
            .ToListAsync(cancellationToken);

        if (bookings.Count == 0)
        {
            return;
        }

        foreach (var booking in bookings)
        {
            booking.Status = BookingStatus.Cancelled;
            booking.CancelledUtc = DateTime.UtcNow;
            booking.CancelledByUserId = _currentUser.UserId;
            booking.CancellationReason = reason;
            booking.ModifiedDate = DateTime.UtcNow;
        }

        await _db.SaveChangesAsync(cancellationToken);
    }

    /// <summary>
    /// The pass's run as a half-open UTC window: midnight IST on the first day to
    /// midnight IST after the last, matching <c>StartUtc &lt; end &amp;&amp; start &lt; EndUtc</c>.
    /// </summary>
    private static (DateTime StartUtc, DateTime EndUtc) WindowFor(DateOnly startDate, int validityDays)
    {
        var days = Math.Max(1, validityDays);
        var startUtc = IstClock.ToUtc(startDate.ToDateTime(TimeOnly.MinValue));
        return (startUtc, startUtc.AddDays(days));
    }

    private async Task<int> DeskTypeIdAsync(CancellationToken cancellationToken)
    {
        var type = await _db.WorkspaceTypes
            .AsNoTracking()
            .FirstOrDefaultAsync(t => t.TypeCode == "DESK" && !t.IsDeleted, cancellationToken)
            ?? throw new NotFoundException("WorkspaceType", "DESK");
        return type.WorkspaceTypeId;
    }

    /// <summary>
    /// Copied from the booking engine deliberately rather than re-expressed: one rule,
    /// one shape. UPDLOCK/HOLDLOCK take a range lock, so a second buyer blocks here
    /// instead of writing a second booking for the same desk.
    /// </summary>
    private async Task<int> CountConflictsWithRangeLocksAsync(
        int workspaceId,
        DateTime startUtc,
        DateTime endUtc,
        CancellationToken cancellationToken)
    {
        const string sql = """
            SELECT
              (SELECT COUNT(*) FROM dbo.TRN_Booking WITH (UPDLOCK, HOLDLOCK)
                WHERE WorkspaceId = @workspaceId AND IsDeleted = 0
                  AND Status IN (1,2,3)
                  AND StartUtc < @endUtc AND @startUtc < EndUtc)
            + (SELECT COUNT(*) FROM dbo.TRN_WorkspaceBlock WITH (UPDLOCK, HOLDLOCK)
                WHERE WorkspaceId = @workspaceId AND IsDeleted = 0 AND IsActive = 1
                  AND StartUtc < @endUtc AND @startUtc < EndUtc);
            """;

        return await _db.Database
            .SqlQueryRaw<int>(
                sql,
                new Microsoft.Data.SqlClient.SqlParameter("@workspaceId", workspaceId),
                new Microsoft.Data.SqlClient.SqlParameter("@startUtc", startUtc),
                new Microsoft.Data.SqlClient.SqlParameter("@endUtc", endUtc))
            .SingleAsync(cancellationToken);
    }
}
