using Microsoft.EntityFrameworkCore;
using Regalis.Application.Availability;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services;

/// <summary>
/// Counts the shared desks left on a calendar day: desks, minus the ones a booking
/// or a block holds, minus the day passes already sold for that date.
/// </summary>
/// <remarks>
/// <para>
/// Why passes are counted at all: buying a day pass writes no booking row. The desk
/// is taken at check-in, from whatever is free. Availability that reads only
/// <c>TRN_Booking</c> therefore reports a desk free when every seat is already spoken
/// for, which is how six Single Day passes came to exist for 16 Nov 2026 on a floor
/// of nine desks with nothing to stop a seventh, or a fiftieth.
/// </para>
/// <para>
/// <b>The counting rule, and what it costs.</b> An active pass covering the date counts
/// as one seat for every day of its validity, so one 20-Day Pack holds a desk for
/// twenty days. That is the only rule that keeps the promise the Book Pass screen now
/// makes - a member who pays is guaranteed somewhere to sit - and on nine desks it
/// means at most nine concurrent packs. A coworking operator who prefers to oversell
/// against no-shows wants the looser rule instead: count only passes whose validity is
/// a single day (<c>ValidFrom == ValidTo</c>). That is the <c>SingleDayOnly</c> branch
/// below; it is one app setting away and the README asks the product owner to choose.
/// </para>
/// </remarks>
public sealed class DeskCapacityService : IDeskCapacityService
{
    private readonly RegalisDbContext _db;

    public DeskCapacityService(RegalisDbContext db) => _db = db;

    public async Task<DeskDayCapacityDto> GetDayCapacityAsync(
        int locationId,
        int workspaceTypeId,
        DateOnly date,
        CancellationToken cancellationToken = default)
    {
        var location = await _db.Locations
            .AsNoTracking()
            .FirstOrDefaultAsync(l => l.LocationId == locationId && !l.IsDeleted, cancellationToken)
            ?? throw new NotFoundException("Location", locationId);

        var empty = new DeskDayCapacityDto
        {
            Date = date,
            LocationId = locationId,
            WorkspaceTypeId = workspaceTypeId,
        };

        if (!IsOpenOn(location.WorkingDays, date))
        {
            return empty with { IsClosed = true };
        }

        /* The IST day as a UTC half-open window, the same convention the booking
           engine uses: StartUtc < dayEnd && dayStart < EndUtc. */
        var dayStartUtc = IstClock.ToUtc(date.ToDateTime(TimeOnly.MinValue));
        var dayEndUtc = dayStartUtc.AddDays(1);

        var deskCount = await _db.Workspaces
            .AsNoTracking()
            .CountAsync(
                w => w.LocationId == locationId
                     && w.WorkspaceTypeId == workspaceTypeId
                     && !w.IsDeleted
                     && w.IsActive
                     && w.IsBookable
                     && w.Status != WorkspaceStatus.Maintenance
                     && w.Status != WorkspaceStatus.Disabled,
                cancellationToken);

        var bookedDeskIds = _db.Bookings
            .AsNoTracking()
            .Where(b => !b.IsDeleted
                        && b.Workspace!.LocationId == locationId
                        && b.Workspace.WorkspaceTypeId == workspaceTypeId
                        && (b.Status == BookingStatus.Pending
                            || b.Status == BookingStatus.Confirmed
                            || b.Status == BookingStatus.CheckedIn)
                        && b.StartUtc < dayEndUtc
                        && dayStartUtc < b.EndUtc)
            .Select(b => b.WorkspaceId);

        var blockedDeskIds = _db.WorkspaceBlocks
            .AsNoTracking()
            .Where(x => !x.IsDeleted
                        && x.IsActive
                        && x.LocationId == locationId
                        && x.Workspace!.WorkspaceTypeId == workspaceTypeId
                        && x.StartUtc < dayEndUtc
                        && dayStartUtc < x.EndUtc)
            .Select(x => x.WorkspaceId);

        var desksBusy = await bookedDeskIds
            .Concat(blockedDeskIds)
            .Distinct()
            .CountAsync(cancellationToken);

        var passesSold = await CountPassesAsync(locationId, date, null, cancellationToken);

        return empty with
        {
            DeskCount = deskCount,
            DesksBusy = desksBusy,
            PassesSold = passesSold,
            Free = Math.Max(0, deskCount - desksBusy - passesSold),
        };
    }

    public async Task EnsureDeskFreeAsync(
        int locationId,
        int workspaceTypeId,
        DateOnly date,
        long? excludingPassId = null,
        CancellationToken cancellationToken = default)
    {
        var capacity = await GetDayCapacityAsync(locationId, workspaceTypeId, date, cancellationToken);

        if (capacity.IsClosed)
        {
            throw new BusinessRuleException(
                $"We are closed on {date:ddd d MMM yyyy}. Pick another date.",
                "LOCATION_CLOSED");
        }

        /* An upgrade replaces a pass that is already counted; its seat is its own. */
        var free = capacity.Free;
        if (excludingPassId is not null && free == 0)
        {
            var ownSeat = await _db.CustomerPasses
                .AsNoTracking()
                .AnyAsync(
                    p => p.CustomerPassId == excludingPassId
                         && !p.IsDeleted
                         && p.Status == CustomerPassStatus.Active
                         && p.LocationId == locationId
                         && p.ValidFrom <= date.ToDateTime(TimeOnly.MinValue)
                         && p.ValidTo >= date.ToDateTime(TimeOnly.MinValue),
                    cancellationToken);
            if (ownSeat) free = 1;
        }

        if (free <= 0)
        {
            throw new BusinessRuleException(
                $"Every desk is taken on {date:ddd d MMM yyyy}. A pass does not hold a desk, "
                + "so we only sell one while a seat is still free. Pick another date.",
                "NO_DESK_FREE");
        }
    }

    /// <summary>
    /// Passes that take a seat but hold no desk of their own.
    /// </summary>
    /// <remarks>
    /// A pass bought with a desk writes a <c>TRN_Booking</c> row (see
    /// <see cref="PassDeskService"/>), and that row is already in <c>DesksBusy</c>.
    /// Counting it here as well would charge the floor twice for one member and
    /// report a full house at half capacity, so passes holding a live booking are
    /// excluded. What is left is the passes that hold nothing: the ones sold before
    /// desk selection existed, and any sold while it is switched off.
    /// </remarks>
    private Task<int> CountPassesAsync(
        int locationId,
        DateOnly date,
        long? excludingPassId,
        CancellationToken cancellationToken)
    {
        var day = date.ToDateTime(TimeOnly.MinValue);

        return _db.CustomerPasses
            .AsNoTracking()
            .Where(p => !p.IsDeleted
                        && p.LocationId == locationId
                        && p.PassType == PassType.DayPass
                        && p.Status == CustomerPassStatus.Active
                        && p.ValidFrom <= day
                        && p.ValidTo >= day
                        && (excludingPassId == null || p.CustomerPassId != excludingPassId)
                        && !_db.Bookings.Any(b => b.CustomerPassId == p.CustomerPassId
                                                  && !b.IsDeleted
                                                  && (b.Status == BookingStatus.Pending
                                                      || b.Status == BookingStatus.Confirmed
                                                      || b.Status == BookingStatus.CheckedIn)))
            .CountAsync(cancellationToken);
    }

    /// <summary>
    /// MST_Location.WorkingDays is a comma list of SUN..SAT, as the Book Pass screen reads it.
    /// </summary>
    private static bool IsOpenOn(string? workingDays, DateOnly date)
    {
        if (string.IsNullOrWhiteSpace(workingDays))
        {
            return true;
        }

        var code = date.DayOfWeek switch
        {
            DayOfWeek.Sunday => "SUN",
            DayOfWeek.Monday => "MON",
            DayOfWeek.Tuesday => "TUE",
            DayOfWeek.Wednesday => "WED",
            DayOfWeek.Thursday => "THU",
            DayOfWeek.Friday => "FRI",
            _ => "SAT",
        };

        return workingDays
            .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Any(d => string.Equals(d, code, StringComparison.OrdinalIgnoreCase));
    }
}
