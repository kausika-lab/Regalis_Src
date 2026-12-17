namespace Regalis.Application.Passes;

/// <summary>
/// One desk offered to a day-pass buyer, for <c>GET /api/passes/desk-options</c>.
/// </summary>
/// <remarks>
/// Shaped like the Book Workspace pick list on purpose: a desk that is taken stays on
/// the list with <see cref="IsAvailable"/> false and a reason, so the buyer can see how
/// full the day is instead of wondering where the desks went.
/// </remarks>
public sealed record PassDeskOptionDto
{
    public int WorkspaceId { get; init; }

    public required string WorkspaceCode { get; init; }

    public required string WorkspaceName { get; init; }

    public int? FloorNumber { get; init; }

    /// <summary>Free for every day the pass would run, not just its first.</summary>
    public bool IsAvailable { get; init; }

    /// <summary>"Booked" or "Blocked"; null when the desk is free.</summary>
    public string? UnavailableReason { get; init; }
}
