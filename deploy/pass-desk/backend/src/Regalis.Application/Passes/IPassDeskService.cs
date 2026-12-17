namespace Regalis.Application.Passes;

/// <summary>
/// The desk a day pass holds: which ones can be chosen, and the booking that holds one.
/// </summary>
public interface IPassDeskService
{
    /// <summary>
    /// Desks offered for a pass starting on <paramref name="startDate"/>, taken ones
    /// included and flagged. The pass plan decides how many days the desk must be free
    /// for: a Single Day pass needs one, a 20-Day Pack needs the whole run.
    /// </summary>
    Task<IReadOnlyList<PassDeskOptionDto>> GetDeskOptionsAsync(
        int locationId,
        int passPlanId,
        DateOnly startDate,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Writes the booking that holds <paramref name="workspaceId"/> for the life of the
    /// pass, inside the caller's transaction. Returns the new BookingId.
    /// </summary>
    /// <remarks>
    /// Throws <c>BusinessRuleException("WORKSPACE_NOT_AVAILABLE")</c> if the desk was
    /// taken between the buyer choosing it and paying. The check is made under the same
    /// range locks the booking engine uses, so two buyers cannot both win it.
    /// </remarks>
    Task<long> HoldDeskAsync(
        long customerPassId,
        int workspaceId,
        bool paidInFull,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Cancels the holding booking when a pass is cancelled, refunded or released
    /// unpaid, so the desk goes back on sale. Silent when the pass holds no desk.
    /// </summary>
    Task ReleaseDeskAsync(
        long customerPassId,
        string reason,
        CancellationToken cancellationToken = default);
}
