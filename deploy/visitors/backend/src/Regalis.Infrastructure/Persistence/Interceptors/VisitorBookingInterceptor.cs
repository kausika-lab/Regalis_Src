using System;
using System.Collections.Generic;
using System.Data.Common;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Services.Visitors;
using BookingEntity = Regalis.Domain.Entities.Booking.Booking;

namespace Regalis.Infrastructure.Persistence.Interceptors;

/// <summary>
/// Who is coming (kit deploy/visitors): the hook on BOOKING CONFIRMED, by any route (wallet, pay later at the front
/// desk, online, admin), not on payment success. While saving, it notes every booking whose Status becomes Confirmed,
/// or Cancelled / Expired. Once that save is committed (after the transaction commits when there is one; a rolled-back
/// transaction is forgotten), it creates the guests' visits and invitations, or cancels them, in a scope of its own.
/// A failure here is logged and never undoes or fails the booking; the visitor worker's sweep finishes it later.
/// </summary>
public sealed class VisitorBookingInterceptor(IServiceScopeFactory scopes, ILogger<VisitorBookingInterceptor> logger) : SaveChangesInterceptor, IDbTransactionInterceptor
{
	private readonly HashSet<long> _confirmedSeen = new();
	private readonly HashSet<long> _cancelledSeen = new();
	private readonly List<BookingEntity> _addedSeen = new();
	private readonly HashSet<long> _confirmedReady = new();
	private readonly HashSet<long> _cancelledReady = new();

	public override InterceptionResult<int> SavingChanges(DbContextEventData eventData, InterceptionResult<int> result)
	{
		Collect(eventData.Context);
		return base.SavingChanges(eventData, result);
	}

	public override ValueTask<InterceptionResult<int>> SavingChangesAsync(DbContextEventData eventData, InterceptionResult<int> result, CancellationToken cancellationToken = default)
	{
		Collect(eventData.Context);
		return base.SavingChangesAsync(eventData, result, cancellationToken);
	}

	public override int SavedChanges(SaveChangesCompletedEventData eventData, int result)
	{
		// Synchronous saves are not used by the booking code; the worker's sweep picks them up.
		Promote();
		return base.SavedChanges(eventData, result);
	}

	public override async ValueTask<int> SavedChangesAsync(SaveChangesCompletedEventData eventData, int result, CancellationToken cancellationToken = default)
	{
		Promote();
		if (eventData.Context?.Database.CurrentTransaction == null)
		{
			await FlushAsync(cancellationToken);
		}
		return await base.SavedChangesAsync(eventData, result, cancellationToken);
	}

	public override void SaveChangesFailed(DbContextErrorEventData eventData)
	{
		ForgetSeen();
		base.SaveChangesFailed(eventData);
	}

	public override Task SaveChangesFailedAsync(DbContextErrorEventData eventData, CancellationToken cancellationToken = default)
	{
		ForgetSeen();
		return base.SaveChangesFailedAsync(eventData, cancellationToken);
	}

	public async Task TransactionCommittedAsync(DbTransaction transaction, TransactionEndEventData eventData, CancellationToken cancellationToken = default) =>
		await FlushAsync(cancellationToken);

	public void TransactionRolledBack(DbTransaction transaction, TransactionEndEventData eventData) => ForgetReady();

	public Task TransactionRolledBackAsync(DbTransaction transaction, TransactionEndEventData eventData, CancellationToken cancellationToken = default)
	{
		ForgetReady();
		return Task.CompletedTask;
	}

	private void Collect(DbContext? context)
	{
		if (context == null)
		{
			return;
		}
		foreach (var e in context.ChangeTracker.Entries<BookingEntity>())
		{
			if (e.State == EntityState.Added)
			{
				if (e.Entity.Status == BookingStatus.Confirmed)
				{
					_addedSeen.Add(e.Entity);
				}
				continue;
			}
			if (e.State != EntityState.Modified)
			{
				continue;
			}
			var p = e.Property(b => b.Status);
			if (!p.IsModified || Equals(p.OriginalValue, p.CurrentValue))
			{
				continue;
			}
			if (p.CurrentValue == BookingStatus.Confirmed)
			{
				_confirmedSeen.Add(e.Entity.BookingId);
			}
			else if (p.CurrentValue is BookingStatus.Cancelled or BookingStatus.Expired)
			{
				_cancelledSeen.Add(e.Entity.BookingId);
			}
		}
	}

	private void Promote()
	{
		_confirmedReady.UnionWith(_confirmedSeen);
		_confirmedReady.UnionWith(_addedSeen.Where(b => b.BookingId > 0).Select(b => b.BookingId));
		_cancelledReady.UnionWith(_cancelledSeen);
		ForgetSeen();
	}

	private void ForgetSeen()
	{
		_confirmedSeen.Clear();
		_cancelledSeen.Clear();
		_addedSeen.Clear();
	}

	private void ForgetReady()
	{
		ForgetSeen();
		_confirmedReady.Clear();
		_cancelledReady.Clear();
	}

	private async Task FlushAsync(CancellationToken ct)
	{
		if (_confirmedReady.Count == 0 && _cancelledReady.Count == 0)
		{
			return;
		}
		List<long> confirmed = _confirmedReady.ToList();
		List<long> cancelled = _cancelledReady.Except(confirmed).ToList();
		_confirmedReady.Clear();
		_cancelledReady.Clear();
		try
		{
			using IServiceScope scope = scopes.CreateScope();
			VisitorAttendeeFlow flow = scope.ServiceProvider.GetRequiredService<VisitorAttendeeFlow>();
			foreach (long id in confirmed)
			{
				await flow.MaterialiseAsync(id, "whatsapp", true, CancellationToken.None);
			}
			foreach (long id in cancelled)
			{
				await flow.CancelForBookingAsync(id, "The booking was cancelled or released.", CancellationToken.None);
			}
		}
		catch (Exception ex)
		{
			logger.LogError(ex, "Who is coming: visitor records for bookings {Ids} not finished; the visitor worker will retry", string.Join(",", confirmed.Concat(cancelled)));
		}
	}
}
