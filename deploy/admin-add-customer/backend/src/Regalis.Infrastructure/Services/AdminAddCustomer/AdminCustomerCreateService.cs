using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;
using Microsoft.Extensions.Logging;
using Regalis.Application.Administration;
using Regalis.Application.Administration.AdminAddCustomer;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services.AdminAddCustomer;

/// <summary>
/// admin-add-customer kit (30 Nov 2026). Admin -> Customers -> "Add New Customer".
///
/// The account is created by the Customers module, <see cref="IUserAdminService.CreateUserAsync"/>, the
/// path admin "New user", CRM "convert" and the quotation-account kit use: duplicate check, CUSTOMER role,
/// wallet, password history, "New profile created" admin alert, MustChangePassword, email marked verified.
/// The user type and role are fixed here (customer); nothing in the request can make a staff account.
/// As CRM does, the password is random and told to nobody; that path sends no mail, so none is sent. The
/// customer signs in with "Forgot password" or Google.
///
/// The registration profile fields (structured address, date of birth, gender, GSTIN) are set on the new
/// MST_User row before its first save, so the row is inserted once, complete, and the audit interceptor
/// writes one CREATE row with every field. The whole create runs in one transaction.
///
/// Duplicates (email, or mobile in either the +91 or the 10-digit form; soft-deleted accounts ignored, as
/// the unique indexes do) are refused with field errors so the form can show them inline.
/// </summary>
public sealed class AdminCustomerCreateService(
    RegalisDbContext db,
    IUserAdminService userAdmin,
    ILogger<AdminCustomerCreateService> logger) : IAdminCustomerCreateService
{
    public async Task<UserDetailDto> CreateAsync(AdminCreateCustomerRequest request, CancellationToken ct = default)
    {
        string name = request.FullName.Trim();
        string email = request.Email.Trim();
        string mobile = request.MobileNumber.Trim();
        string[] aliases = MobileNumbers.Aliases(mobile);

        var errors = new List<ApiError>();
        var byEmail = await db.Users.AsNoTracking()
            .Where(u => u.Email == email)
            .Select(u => new { u.UserId, u.UserType, u.FullName })
            .FirstOrDefaultAsync(ct);
        if (byEmail != null)
        {
            errors.Add(new ApiError("DUPLICATE_RECORD", Taken("email address", byEmail.UserType, byEmail.UserId, byEmail.FullName), "email"));
        }
        var byMobile = await db.Users.AsNoTracking()
            .Where(u => aliases.Contains(u.MobileNumber))
            .Select(u => new { u.UserId, u.UserType, u.FullName })
            .FirstOrDefaultAsync(ct);
        if (byMobile != null)
        {
            errors.Add(new ApiError("DUPLICATE_RECORD", Taken("mobile number", byMobile.UserType, byMobile.UserId, byMobile.FullName), "mobileNumber"));
        }
        if (request.DefaultLocationId.HasValue
            && !await db.Locations.AsNoTracking().AnyAsync(l => l.LocationId == request.DefaultLocationId.Value && l.IsActive, ct))
        {
            errors.Add(new ApiError("VALIDATION_ERROR", "Pick a location from the list.", "defaultLocationId"));
        }
        if (errors.Count > 0)
        {
            throw new AppValidationException(errors);
        }

        int customerRole = await db.Roles.AsNoTracking().Where(r => r.RoleCode == "CUSTOMER").Select(r => r.RoleId).FirstOrDefaultAsync(ct);
        if (customerRole == 0)
        {
            throw new BusinessRuleException("The customer account could not be created: the CUSTOMER role is missing.");
        }

        var create = new CreateUserRequest(name, email, mobile, TemporaryPassword(), (byte)UserType.Customer,
            new[] { customerRole }, Clean(request.CompanyName), request.DefaultLocationId);
        var check = new CreateUserRequestValidator().Validate(create);
        if (!check.IsValid)
        {
            throw new AppValidationException(check.Errors
                .Select(e => new ApiError("VALIDATION_ERROR", e.ErrorMessage, char.ToLowerInvariant(e.PropertyName[0]) + e.PropertyName[1..]))
                .ToList());
        }

        // Fills the registration fields on the new row when CreateUserAsync adds it (before its first save).
        void OnTracked(object? sender, EntityTrackedEventArgs e)
        {
            if (!e.FromQuery && e.Entry.State == EntityState.Added && e.Entry.Entity is User user
                && user.UserType == UserType.Customer && string.Equals(user.Email, email, StringComparison.OrdinalIgnoreCase))
            {
                ApplyProfile(user, request);
            }
        }

        try
        {
            return await db.Database.CreateExecutionStrategy().ExecuteAsync(async () =>
            {
                db.ChangeTracker.Clear();
                await using var tx = await db.Database.BeginTransactionAsync(ct);
                db.ChangeTracker.Tracked += OnTracked;
                try
                {
                    UserDetailDto created = await userAdmin.CreateUserAsync(create, ct);
                    await tx.CommitAsync(ct);
                    logger.LogInformation("Customer {UserId} created by an administrator from the Customers page", created.UserId);
                    return created;
                }
                finally
                {
                    db.ChangeTracker.Tracked -= OnTracked;
                }
            });
        }
        catch (DbUpdateException ex) when ((ex.InnerException?.Message ?? "").Contains("UX_User_", StringComparison.Ordinal))
        {
            // Lost a race with another create (UX_User_Email / UX_User_Mobile).
            db.ChangeTracker.Clear();
            throw new AppValidationException(new[]
            {
                new ApiError("DUPLICATE_RECORD", "An account with this email address or mobile number was created a moment ago. Search for it in the list.", "email")
            });
        }
    }

    private static string Taken(string what, UserType type, long id, string fullName) =>
        type == UserType.Customer
            ? $"This {what} already belongs to customer {fullName} (#{id})."
            : $"This {what} belongs to a staff account and cannot be used for a customer.";

    /// <summary>As self-registration stores them (AuthService.ApplyProfileFields).</summary>
    private static void ApplyProfile(User user, AdminCreateCustomerRequest r)
    {
        user.AddressLine1 = Clean(r.AddressLine1);
        user.AddressLine2 = Clean(r.AddressLine2);
        user.City = Clean(r.City);
        user.State = Clean(r.State);
        user.Country = Clean(r.Country);
        user.PostalCode = Clean(r.PostalCode);
        user.DateOfBirth = r.DateOfBirth;
        user.Gender = r.Gender is 1 or 2 or 4 ? (Gender)r.Gender.Value : null;
        user.Gstin = Clean(r.Gstin)?.ToUpperInvariant();
        string address = string.Join(", ", new[] { user.AddressLine1, user.AddressLine2, user.City, user.State, user.PostalCode, user.Country }
            .Where(p => !string.IsNullOrWhiteSpace(p)));
        if (address.Length > 0)
        {
            user.Address = address.Length > 500 ? address[..500] : address;
        }
    }

    private static string? Clean(string? value) => string.IsNullOrWhiteSpace(value) ? null : value.Trim();

    /// <summary>A password nobody is told (as CRM conversion and the quotation-account kit do); it meets the password rule.</summary>
    private static string TemporaryPassword()
    {
        const string chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";
        Span<byte> bytes = stackalloc byte[16];
        RandomNumberGenerator.Fill(bytes);
        char[] pw = new char[16];
        for (int i = 0; i < pw.Length; i++)
        {
            pw[i] = chars[bytes[i] % chars.Length];
        }
        return new string(pw) + "Qa7#";
    }
}
