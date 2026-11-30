using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Entities.Masters;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services;

/// <summary>
/// meeting-room-slots kit (30 Nov 2026): the booking rules of the Meeting Room workspace type
/// (MST_WorkspaceType.TypeCode = MEETING_ROOM). No other type reads anything here.
/// <list type="bullet">
/// <item>A booking is a whole number of hours (60, 120 ... up to Booking.MaxMinutes) on one date.</item>
/// <item>Start times are the location's opening time (IST) and then every (60 + gap) minutes:
/// 08:00, 09:10, 10:20 ... with the default gap of 10. A start is offered only when the booking
/// ends by closing time.</item>
/// <item>No other booking or block on the same room may fall within the gap before the start or
/// after the end. Holds, confirmations, staff bookings, reschedules and extensions all check this
/// in <see cref="BookingEngineLocks"/>; the slot and workspace lists in AvailabilityService show it.</item>
/// </list>
/// The gap is the setting Booking.MeetingRoomGapMinutes (MST_AppSetting).
/// </summary>
internal static class MeetingRoomRules
{
	/// <summary>The seeded workspace type code of meeting rooms.</summary>
	public const string TypeCode = "MEETING_ROOM";

	public const string GapSettingKey = "Booking.MeetingRoomGapMinutes";

	/// <summary>Used only when the setting row is missing.</summary>
	public const int DefaultGapMinutes = 10;

	/// <summary>Meeting rooms are booked by the whole hour.</summary>
	public const int HourMinutes = 60;

	public static Task<bool> IsMeetingRoomTypeAsync(RegalisDbContext db, int workspaceTypeId, CancellationToken ct)
	{
		return db.WorkspaceTypes.AsNoTracking().AnyAsync(t => t.WorkspaceTypeId == workspaceTypeId && t.TypeCode == TypeCode, ct);
	}

	public static async Task<int> GapMinutesAsync(ISettingService settings, CancellationToken ct)
	{
		int gap = await settings.GetIntAsync(GapSettingKey, DefaultGapMinutes, ct);
		return gap < 0 ? 0 : gap;
	}

	/// <summary>Minutes between two start times: an hour plus the gap.</summary>
	public static int StepMinutes(int gap) => HourMinutes + gap;

	/// <summary>The duration the slot list is drawn for: the one asked for when it is whole
	/// hours, otherwise one hour.</summary>
	public static int SlotDuration(int? requestedMinutes)
	{
		return requestedMinutes is int d && d >= HourMinutes && d % HourMinutes == 0 ? d : HourMinutes;
	}

	/// <summary>The start times (UTC) of a date: opening time, then every step, while a booking
	/// of <paramref name="durationMinutes"/> still ends by closing time.</summary>
	public static List<DateTime> StartsUtc(Location location, DateOnly date, int durationMinutes, int gap)
	{
		DateTime open = date.ToDateTime(location.WorkingHoursStart);
		DateTime close = date.ToDateTime(location.WorkingHoursEnd);
		List<DateTime> starts = new List<DateTime>();
		for (DateTime s = open; s.AddMinutes(durationMinutes) <= close; s = s.AddMinutes(StepMinutes(gap)))
		{
			starts.Add(IstClock.ToUtc(s));
		}
		return starts;
	}

	/// <summary>Refuses a duration that is not a whole number of hours.</summary>
	public static void CheckDuration(int durationMinutes)
	{
		if (durationMinutes < HourMinutes || durationMinutes % HourMinutes != 0)
		{
			throw new BusinessRuleException("A meeting room is booked by the whole hour (1, 2, 3 ... hours).");
		}
	}

	/// <summary>Refuses a start that is not on the meeting-room grid of its date. A start before
	/// opening time is left to the working-hours check that follows.</summary>
	public static void CheckStart(Location location, DateTime startIst, int gap)
	{
		DateTime open = startIst.Date + location.WorkingHoursStart.ToTimeSpan();
		if (startIst < open)
		{
			return;
		}
		int step = StepMinutes(gap);
		if ((startIst - open).Ticks % TimeSpan.FromMinutes(step).Ticks != 0)
		{
			throw new BusinessRuleException($"Meeting room bookings start at {open:HH\\:mm} IST and then every {step} minutes ({open:HH\\:mm}, {open.AddMinutes(step):HH\\:mm}, {open.AddMinutes(2 * step):HH\\:mm} ...), so every booking has a {gap}-minute gap before and after it.");
		}
	}
}
