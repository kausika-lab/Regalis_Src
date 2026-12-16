using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Crm.CustomerFollowUps;

// customer-followups kit (16 Dec 2026). Admin -> Customers -> "Follow-ups" opens CRM -> Follow-ups with that customer
// selected. Decision (user, 16 Dec 2026): a customer's follow-ups are their OWN list (TRN_CrmCustomerFollowUp), not CRM
// leads, so customers never show in Leads, Pipeline or the CRM reports. They appear for the selected customer and in
// the Overdue / Today / Next 7 days columns of the Follow-ups board, and the owner gets the same in-app reminder.
// Add and Done take the CRM's own request bodies (CrmFollowUpRequest, CrmFollowUpDoneRequest).

public record CustomerFollowUpDto(
    long CustomerFollowUpId,
    long CustomerId,
    string CustomerName,
    string? Company,
    DateTime DueUtc,
    string WhatToDo,
    string Kind,
    long? OwnerUserId,
    string? OwnerName,
    bool IsDone,
    string? Outcome,
    DateTime? DoneUtc,
    string? DoneByName,
    bool IsOverdue,
    int LateMinutes,
    DateTime CreatedUtc,
    string? CreatedByName);

public record CustomerFollowUpCustomerDto(
    long CustomerId,
    string FullName,
    string Email,
    string? Mobile,
    string? Company,
    byte Status,
    DateTime CustomerSince);

/// <summary>A CRM lead that is this customer (linked on conversion, or the same email or mobile), with its follow-ups, read only.</summary>
public record CustomerLeadHistoryDto(
    long LeadId,
    string LeadNumber,
    string LeadName,
    string StatusName,
    bool IsClosed,
    DateTime CreatedUtc,
    List<CustomerLeadFollowUpDto> FollowUps);

public record CustomerLeadFollowUpDto(DateTime DueUtc, string WhatToDo, string Kind, bool IsDone, string? Outcome, string? OwnerName);

public record CustomerFollowUpsDto(
    CustomerFollowUpCustomerDto Customer,
    List<CustomerFollowUpDto> Pending,
    List<CustomerFollowUpDto> Done,
    List<CustomerLeadHistoryDto> Leads);

public record CustomerFollowUpBoardDto(
    List<CustomerFollowUpDto> Overdue,
    List<CustomerFollowUpDto> Today,
    List<CustomerFollowUpDto> Week);

public record CustomerPickDto(long CustomerId, string FullName, string Email, string? Mobile, string? Company);

public interface ICustomerFollowUpService
{
    Task<CustomerFollowUpsDto> GetAsync(long customerId, CancellationToken ct = default);
    Task<CustomerFollowUpsDto> AddAsync(long customerId, Regalis.Application.Crm.CrmFollowUpRequest request, CancellationToken ct = default);
    Task<CustomerFollowUpsDto> DoneAsync(long followUpId, Regalis.Application.Crm.CrmFollowUpDoneRequest request, CancellationToken ct = default);
    Task<CustomerFollowUpBoardDto> GetBoardAsync(string? scope, CancellationToken ct = default);
    Task<List<CustomerPickDto>> SearchAsync(string? search, CancellationToken ct = default);
}
