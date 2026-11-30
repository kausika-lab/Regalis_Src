using System;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using FluentValidation;

namespace Regalis.Application.Administration.AdminAddCustomer;

/// <summary>
/// admin-add-customer kit (30 Nov 2026). Admin -> Customers -> "Add New Customer".
/// The fields a customer gives at self-registration (RegisterRequest), without a password: the account
/// gets a random password nobody is told and the customer signs in with "Forgot password" or Google.
/// Optional: CompanyName, Gstin, DefaultLocationId (home location). Everything else is required, as on
/// the Register page.
/// </summary>
public record AdminCreateCustomerRequest(
    string FullName,
    string Email,
    string MobileNumber,
    string? CompanyName,
    string AddressLine1,
    string AddressLine2,
    string City,
    string State,
    string Country,
    string PostalCode,
    DateOnly? DateOfBirth,
    byte? Gender,
    string? Gstin = null,
    int? DefaultLocationId = null);

/// <summary>Creates a customer account for an administrator. Never a staff account.</summary>
public interface IAdminCustomerCreateService
{
    Task<UserDetailDto> CreateAsync(AdminCreateCustomerRequest request, CancellationToken ct = default);
}

/// <summary>
/// The Register page's rules (RegisterPage schema + RegisterRequestValidator), with the profile fields
/// required as the Register page requires them. Messages are the Register page's.
/// </summary>
public class AdminCreateCustomerRequestValidator : AbstractValidator<AdminCreateCustomerRequest>
{
    public AdminCreateCustomerRequestValidator()
    {
        RuleFor(x => x.FullName).NotEmpty().WithMessage("Name is required.").MaximumLength(150);
        RuleFor(x => x.Email).NotEmpty().WithMessage("Enter an email address.")
            .EmailAddress().WithMessage("Enter a valid email address, e.g. name@example.com.").MaximumLength(256);
        RuleFor(x => x.MobileNumber).NotEmpty().WithMessage("Enter a mobile number.")
            .Matches("^\\+?[0-9]{10,15}$").WithMessage("Enter a valid mobile number (10–15 digits).");
        RuleFor(x => x.CompanyName).MaximumLength(200).WithMessage("Keep this under 200 characters.");
        RuleFor(x => x.AddressLine1).NotEmpty().WithMessage("Address line 1 is required.").MaximumLength(200).WithMessage("Keep this under 200 characters.");
        RuleFor(x => x.AddressLine2).NotEmpty().WithMessage("Address line 2 is required.").MaximumLength(200).WithMessage("Keep this under 200 characters.");
        RuleFor(x => x.City).NotEmpty().WithMessage("City is required.").MaximumLength(100).WithMessage("Keep this under 100 characters.");
        RuleFor(x => x.State).NotEmpty().WithMessage("State is required.").MaximumLength(100).WithMessage("Keep this under 100 characters.");
        RuleFor(x => x.Country).NotEmpty().WithMessage("Country is required.").MaximumLength(100).WithMessage("Keep this under 100 characters.");
        RuleFor(x => x.PostalCode).NotEmpty().WithMessage("Postal code is required.")
            .Matches("^[1-9][0-9]{5}$").WithMessage("Enter a valid 6-digit PIN code.");
        // Separate rules: a When() on a chain would also switch off the NotNull before it.
        RuleFor(x => x.DateOfBirth).NotNull().WithMessage("Date of birth is required.");
        RuleFor(x => x.DateOfBirth).Must(d => d < DateOnly.FromDateTime(DateTime.UtcNow)).When(x => x.DateOfBirth.HasValue).WithMessage("Date of birth must be in the past.");
        RuleFor(x => x.Gender).NotNull().WithMessage("Select a gender.");
        RuleFor(x => x.Gender).Must(g => g == 1 || g == 2 || g == 4).When(x => x.Gender.HasValue).WithMessage("Select a gender from the list.");
        RuleFor(x => x.Gstin).Matches("^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[A-Z0-9]{1}Z[A-Z0-9]{1}$", RegexOptions.IgnoreCase)
            .When(x => !string.IsNullOrWhiteSpace(x.Gstin)).WithMessage("Enter a valid 15-character GSTIN.");
        RuleFor(x => x.DefaultLocationId).GreaterThan(0).When(x => x.DefaultLocationId.HasValue).WithMessage("Pick a location from the list.");
    }
}
