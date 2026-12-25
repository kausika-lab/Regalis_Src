using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Regalis.Domain.Entities.Documents;

namespace Regalis.Infrastructure.Persistence.Configurations;

// Documents module (deploy/documents). Tables are created by db/migrations/20261224120000_Documents.sql.

public class DocRequiredItemConfiguration : IEntityTypeConfiguration<DocRequiredItem>
{
	public void Configure(EntityTypeBuilder<DocRequiredItem> b)
	{
		b.ToTable("MST_DocRequiredItem");
		b.HasKey(x => x.RequiredItemId);
		b.Property(x => x.MembershipType).HasConversion<byte>();
		b.Property(x => x.Side).HasConversion<byte>();
		b.Property(x => x.Kind).HasConversion<byte?>();
		b.Property(x => x.Name).HasMaxLength(160).IsRequired();
		b.Property(x => x.HelpText).HasMaxLength(400);
		b.Property(x => x.AppliesWhen).HasMaxLength(120);
		b.Property(x => x.PurposeText).HasMaxLength(120);
	}
}

public class CustomerDocumentConfiguration : IEntityTypeConfiguration<CustomerDocument>
{
	public void Configure(EntityTypeBuilder<CustomerDocument> b)
	{
		b.ToTable("TRN_CustomerDocument");
		b.HasKey(x => x.CustomerDocumentId);
		b.Property(x => x.Direction).HasConversion<byte>();
		b.Property(x => x.State).HasConversion<byte>();
		b.Property(x => x.Kind).HasConversion<byte?>();
		b.Property(x => x.Title).HasMaxLength(160);
		b.Property(x => x.CustomerNote).HasMaxLength(300);
		b.Property(x => x.DeclarationText).HasMaxLength(1000);
		b.Property(x => x.AcceptedDeclaration).HasMaxLength(1000);
		b.Property(x => x.RejectionReason).HasMaxLength(500);
		b.Property(x => x.NotApplicableReason).HasMaxLength(200);
		b.Property(x => x.ReleasedEarlyReason).HasMaxLength(500);
		b.HasIndex(x => new { x.CustomerId, x.Direction });
	}
}

public class DocumentVersionConfiguration : IEntityTypeConfiguration<DocumentVersion>
{
	public void Configure(EntityTypeBuilder<DocumentVersion> b)
	{
		b.ToTable("TRN_DocumentVersion");
		b.HasKey(x => x.VersionId);
		b.Property(x => x.FileName).HasMaxLength(260).IsRequired();
		b.Property(x => x.StoredName).HasMaxLength(80).IsRequired();
		b.Property(x => x.ContentType).HasMaxLength(120).IsRequired();
		b.Property(x => x.ThumbStoredName).HasMaxLength(80);
		b.HasIndex(x => x.CustomerDocumentId);
	}
}

public class DocumentAccessLogConfiguration : IEntityTypeConfiguration<DocumentAccessLog>
{
	public void Configure(EntityTypeBuilder<DocumentAccessLog> b)
	{
		b.ToTable("TRN_DocumentAccessLog");
		b.HasKey(x => x.AccessLogId);
		b.Property(x => x.Action).HasConversion<byte>();
	}
}

public class CompanyDocCategoryConfiguration : IEntityTypeConfiguration<CompanyDocCategory>
{
	public void Configure(EntityTypeBuilder<CompanyDocCategory> b)
	{
		b.ToTable("MST_CompanyDocCategory");
		b.HasKey(x => x.CategoryId);
		b.Property(x => x.Name).HasMaxLength(80).IsRequired();
		b.Property(x => x.ReminderOffsets).HasMaxLength(60);
		b.Property(x => x.DefaultTeam).HasMaxLength(60);
	}
}

public class CompanyDocumentConfiguration : IEntityTypeConfiguration<CompanyDocument>
{
	public void Configure(EntityTypeBuilder<CompanyDocument> b)
	{
		b.ToTable("MST_CompanyDocument");
		b.HasKey(x => x.CompanyDocumentId);
		b.Property(x => x.Name).HasMaxLength(160).IsRequired();
		b.Property(x => x.Issuer).HasMaxLength(160);
		b.Property(x => x.ResponsibleTeam).HasMaxLength(60);
		b.Property(x => x.ReminderOffsets).HasMaxLength(60);
		b.Property(x => x.ArchiveReason).HasMaxLength(300);
	}
}

public class CompanyDocumentVersionConfiguration : IEntityTypeConfiguration<CompanyDocumentVersion>
{
	public void Configure(EntityTypeBuilder<CompanyDocumentVersion> b)
	{
		b.ToTable("TRN_CompanyDocumentVersion");
		b.HasKey(x => x.CompanyVersionId);
		b.Property(x => x.DocNumber).HasMaxLength(80);
		b.Property(x => x.FileName).HasMaxLength(260).IsRequired();
		b.Property(x => x.StoredName).HasMaxLength(80).IsRequired();
		b.Property(x => x.ContentType).HasMaxLength(120).IsRequired();
		b.Property(x => x.Note).HasMaxLength(300);
		b.Property(x => x.IssuedOn).HasColumnType("date");
		b.Property(x => x.ExpiresOn).HasColumnType("date");
		b.HasIndex(x => x.CompanyDocumentId);
	}
}

public class DocumentReminderConfiguration : IEntityTypeConfiguration<DocumentReminder>
{
	public void Configure(EntityTypeBuilder<DocumentReminder> b)
	{
		b.ToTable("TRN_DocumentReminder");
		b.HasKey(x => x.ReminderId);
		b.Property(x => x.Scope).HasConversion<byte>();
		b.Property(x => x.DueDate).HasColumnType("date");
		b.Property(x => x.Recipients).HasMaxLength(600);
		b.Property(x => x.Note).HasMaxLength(600);
	}
}

public class DocumentEventConfiguration : IEntityTypeConfiguration<DocumentEvent>
{
	public void Configure(EntityTypeBuilder<DocumentEvent> b)
	{
		b.ToTable("TRN_DocumentEvent");
		b.HasKey(x => x.EventId);
		b.Property(x => x.Kind).HasMaxLength(40).IsRequired();
		b.Property(x => x.Text).HasMaxLength(600).IsRequired();
		b.Property(x => x.ByLabel).HasMaxLength(120);
	}
}

public class DocCustomerPrefConfiguration : IEntityTypeConfiguration<DocCustomerPref>
{
	public void Configure(EntityTypeBuilder<DocCustomerPref> b)
	{
		b.ToTable("MST_DocCustomerPref");
		b.HasKey(x => x.CustomerId);
		b.Property(x => x.CustomerId).ValueGeneratedNever();
	}
}

public class DocTemplateConfiguration : IEntityTypeConfiguration<DocTemplate>
{
	public void Configure(EntityTypeBuilder<DocTemplate> b)
	{
		b.ToTable("MST_DocTemplate");
		b.HasKey(x => x.TemplateId);
		b.Property(x => x.Kind).HasConversion<byte>();
		b.Property(x => x.Name).HasMaxLength(120).IsRequired();
		b.Property(x => x.Title).HasMaxLength(160).IsRequired();
		b.Property(x => x.Body).IsRequired();
	}
}

public class DocumentSettingConfiguration : IEntityTypeConfiguration<DocumentSetting>
{
	public void Configure(EntityTypeBuilder<DocumentSetting> b)
	{
		b.ToTable("MST_DocumentSetting");
		b.HasKey(x => x.SettingKey);
		b.Property(x => x.SettingKey).HasMaxLength(80);
		b.Property(x => x.SettingValue).HasMaxLength(1000);
	}
}
