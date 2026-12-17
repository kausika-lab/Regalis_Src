namespace Regalis.Application.Availability;

/// <summary>
/// How many shared desks are still free on one calendar day at one location.
/// </summary>
/// <remarks>
/// A day pass reserves no desk: no row is written to <c>TRN_Booking</c> when one is
/// bought, and the credit comes off at check-in. The slot list therefore cannot see
/// passes at all, which is how nine desks came to be sold to any number of members.
/// This is the one place that counts both.
/// </remarks>
public sealed record DeskDayCapacityDto
{
    /// <summary>The IST calendar day asked about.</summary>
    public DateOnly Date { get; init; }

    public int LocationId { get; init; }

    public int WorkspaceTypeId { get; init; }

    /// <summary>True when the location does not work that weekday. Every other count is then 0.</summary>
    public bool IsClosed { get; init; }

    /// <summary>Bookable desks of the type: active, bookable, not in maintenance or disabled.</summary>
    public int DeskCount { get; init; }

    /// <summary>Desks held that day by a live booking (Pending, Confirmed, CheckedIn) or an active block.</summary>
    public int DesksBusy { get; init; }

    /// <summary>Active passes covering the date that still have a credit left. See the service for the rule.</summary>
    public int PassesSold { get; init; }

    /// <summary>DeskCount - DesksBusy - PassesSold, never below zero.</summary>
    public int Free { get; init; }
}
