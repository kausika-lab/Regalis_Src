namespace Regalis.Application.Availability;

/// <summary>
/// Desk capacity for a whole day, counting day passes as well as bookings.
/// </summary>
public interface IDeskCapacityService
{
    /// <summary>
    /// Desks free on <paramref name="date"/>, for the Book Pass screen.
    /// </summary>
    Task<DeskDayCapacityDto> GetDayCapacityAsync(
        int locationId,
        int workspaceTypeId,
        DateOnly date,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Throws <c>BusinessRuleException("NO_DESK_FREE")</c> when the day has no desk left.
    /// Called from the pass purchase path so the rule holds for any caller, not just
    /// the one screen that greys its buttons.
    /// </summary>
    /// <param name="excludingPassId">
    /// A pass being replaced by an upgrade, so its own seat is not counted against it.
    /// </param>
    Task EnsureDeskFreeAsync(
        int locationId,
        int workspaceTypeId,
        DateOnly date,
        long? excludingPassId = null,
        CancellationToken cancellationToken = default);
}
