using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Regalis.Domain.Entities.Visitors;

namespace Regalis.Infrastructure.Persistence.Configurations;

// Visitor Management (deploy/visitors). Tables are created by db/migrations/20261214120000_Visitors.sql.

public class VisitorConfiguration : IEntityTypeConfiguration<Visitor>
{
	public void Configure(EntityTypeBuilder<Visitor> b)
	{
		b.ToTable("MST_Visitor");
		b.HasKey(x => x.VisitorId);
		b.Property(x => x.MobileNumber).HasMaxLength(15).IsRequired();
		b.HasIndex(x => x.MobileNumber).IsUnique();
		b.Property(x => x.FullName).HasMaxLength(120).IsRequired();
		b.Property(x => x.Company).HasMaxLength(120);
		b.Property(x => x.Email).HasMaxLength(160);
	}
}

public class VisitorVisitConfiguration : IEntityTypeConfiguration<VisitorVisit>
{
	public void Configure(EntityTypeBuilder<VisitorVisit> b)
	{
		b.ToTable("TRN_VisitorVisit");
		b.HasKey(x => x.VisitId);
		b.Property(x => x.Code).HasMaxLength(12).IsRequired();
		b.Property(x => x.PassToken).HasMaxLength(48).IsRequired();
		b.HasIndex(x => x.PassToken).IsUnique();
		b.HasIndex(x => new { x.PassMonth, x.PassSeq }).IsUnique();
		b.Property(x => x.VisitorName).HasMaxLength(120).IsRequired();
		b.Property(x => x.VisitorMobile).HasMaxLength(15);
		b.Property(x => x.VisitorCompany).HasMaxLength(120);
		b.Property(x => x.VisitorEmail).HasMaxLength(160);
		b.Property(x => x.HostKind).HasConversion<byte>();
		b.Property(x => x.Purpose).HasConversion<byte>();
		b.Property(x => x.State).HasConversion<byte>();
		b.Property(x => x.RegisteredVia).HasConversion<byte>();
		b.Property(x => x.VisitDate).HasColumnType("date");
		b.Property(x => x.DeskNote).HasMaxLength(140);
		b.Property(x => x.RejectReason).HasMaxLength(200);
		b.HasIndex(x => new { x.VisitDate, x.State });
		b.HasIndex(x => x.VisitorId);
		b.HasIndex(x => x.HostMemberId);
		b.HasIndex(x => x.BookingId);
	}
}

public class VisitorEventConfiguration : IEntityTypeConfiguration<VisitorEvent>
{
	public void Configure(EntityTypeBuilder<VisitorEvent> b)
	{
		b.ToTable("TRN_VisitorEvent");
		b.HasKey(x => x.EventId);
		b.Property(x => x.Kind).HasMaxLength(40).IsRequired();
		b.Property(x => x.ByLabel).HasMaxLength(120);
		b.Property(x => x.Field).HasMaxLength(60);
		b.Property(x => x.OldValue).HasMaxLength(400);
		b.Property(x => x.NewValue).HasMaxLength(400);
		b.Property(x => x.Detail).HasMaxLength(1000);
		b.HasIndex(x => x.VisitId);
	}
}

public class VisitorInvitationConfiguration : IEntityTypeConfiguration<VisitorInvitation>
{
	public void Configure(EntityTypeBuilder<VisitorInvitation> b)
	{
		b.ToTable("TRN_VisitorInvitation");
		b.HasKey(x => x.InvitationId);
		b.Property(x => x.Token).HasMaxLength(48).IsRequired();
		b.HasIndex(x => x.Token).IsUnique();
		b.HasIndex(x => x.VisitId);
		b.Property(x => x.Channel).HasMaxLength(20).IsRequired();
		b.Property(x => x.EmailState).HasMaxLength(20);
		b.Property(x => x.FailureReason).HasMaxLength(400);
	}
}

public class VisitorReceptionTokenConfiguration : IEntityTypeConfiguration<VisitorReceptionToken>
{
	public void Configure(EntityTypeBuilder<VisitorReceptionToken> b)
	{
		b.ToTable("TRN_VisitorReceptionToken");
		b.HasKey(x => x.TokenId);
		b.Property(x => x.Token).HasMaxLength(48).IsRequired();
		b.HasIndex(x => x.Token).IsUnique();
		b.Property(x => x.ShortCode).HasMaxLength(4).IsRequired();
		b.HasIndex(x => new { x.ShortCode, x.ExpiresUtc });
	}
}

public class VisitorDoNotAdmitConfiguration : IEntityTypeConfiguration<VisitorDoNotAdmit>
{
	public void Configure(EntityTypeBuilder<VisitorDoNotAdmit> b)
	{
		b.ToTable("MST_VisitorDoNotAdmit");
		b.HasKey(x => x.DoNotAdmitId);
		b.Property(x => x.MobileNumber).HasMaxLength(15).IsRequired();
		b.Property(x => x.Reason).HasMaxLength(300).IsRequired();
		b.HasIndex(x => x.MobileNumber).IsUnique().HasFilter("[RemovedUtc] IS NULL");
	}
}

public class BookingAttendeeConfiguration : IEntityTypeConfiguration<BookingAttendee>
{
	public void Configure(EntityTypeBuilder<BookingAttendee> b)
	{
		b.ToTable("TRN_BookingAttendee");
		b.HasKey(x => x.AttendeeId);
		b.Property(x => x.Kind).HasConversion<byte>();
		b.Property(x => x.FullName).HasMaxLength(120).IsRequired();
		b.Property(x => x.MobileNumber).HasMaxLength(15);
		b.Property(x => x.Company).HasMaxLength(120);
		b.Property(x => x.Email).HasMaxLength(160);
		b.HasIndex(x => x.BookingId);
	}
}

public class BookingAttendeeStatusConfiguration : IEntityTypeConfiguration<BookingAttendeeStatus>
{
	public void Configure(EntityTypeBuilder<BookingAttendeeStatus> b)
	{
		b.ToTable("TRN_BookingAttendeeStatus");
		b.HasKey(x => x.BookingId);
		b.Property(x => x.BookingId).ValueGeneratedNever();
	}
}

public class VisitorContactHiddenConfiguration : IEntityTypeConfiguration<VisitorContactHidden>
{
	public void Configure(EntityTypeBuilder<VisitorContactHidden> b)
	{
		b.ToTable("TRN_VisitorContactHidden");
		b.HasKey(x => new { x.MemberUserId, x.VisitorId });
	}
}

public class VisitorSettingConfiguration : IEntityTypeConfiguration<VisitorSetting>
{
	public void Configure(EntityTypeBuilder<VisitorSetting> b)
	{
		b.ToTable("MST_VisitorSetting");
		b.HasKey(x => x.SettingKey);
		b.Property(x => x.SettingKey).HasMaxLength(80);
		b.Property(x => x.SettingValue).HasMaxLength(400);
	}
}
