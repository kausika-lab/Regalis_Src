using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.PurchaseWorkflow;

namespace Regalis.Infrastructure.Persistence.Configurations;

public class PurchaseWorkflowEventConfiguration : IEntityTypeConfiguration<PurchaseWorkflowEvent>
{
    public void Configure(EntityTypeBuilder<PurchaseWorkflowEvent> builder)
    {
        builder.ToTable("TRN_PurchaseWorkflowEvent", t =>
            t.HasCheckConstraint("CK_PurchaseWorkflowEvent_Entity", "[EntityType] BETWEEN 1 AND 5"));
        builder.HasKey(x => x.PurchaseWorkflowEventId);
        builder.Property(x => x.EventType).HasMaxLength(60).IsRequired();
        builder.Property(x => x.Detail).HasMaxLength(1000);
        builder.Property(x => x.Amount).HasPrecision(18, 2);
        builder.HasIndex(x => new { x.EntityType, x.EntityId }).HasDatabaseName("IX_PurchaseWorkflowEvent_Entity");
    }
}

public class VendorPaymentRequestConfiguration : IEntityTypeConfiguration<VendorPaymentRequest>
{
    public void Configure(EntityTypeBuilder<VendorPaymentRequest> builder)
    {
        builder.ToTable("TRN_VendorPaymentRequest");
        builder.HasKey(x => x.VendorPaymentRequestId);
        builder.Property(x => x.IdempotencyKey).HasMaxLength(64).IsRequired();
        builder.Property(x => x.RequestHash).HasMaxLength(64);
        builder.HasIndex(x => x.IdempotencyKey).IsUnique().HasDatabaseName("UX_VendorPaymentRequest_Key");
    }
}

public class ExpenseDetailConfiguration : IEntityTypeConfiguration<ExpenseDetail>
{
    public void Configure(EntityTypeBuilder<ExpenseDetail> builder)
    {
        builder.ToTable("TRN_ExpenseDetail", t =>
        {
            t.HasCheckConstraint("CK_ExpenseDetail_Gst", "[GstAmount] >= 0 AND ([GstRate] IS NULL OR ([GstRate] >= 0 AND [GstRate] <= 28))");
        });
        builder.HasKey(x => x.ExpenseId);
        builder.Property(x => x.ExpenseId).ValueGeneratedNever();
        builder.Property(x => x.VendorName).HasMaxLength(200);
        builder.Property(x => x.GstRate).HasPrecision(5, 2);
        builder.Property(x => x.GstAmount).HasPrecision(18, 2);
        builder.Property(x => x.PaymentReference).HasMaxLength(100);
        builder.HasOne<Expense>().WithMany().HasForeignKey(x => x.ExpenseId).OnDelete(DeleteBehavior.Restrict);
    }
}
