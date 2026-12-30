-- Adds Workspace.MonthlyTerms: which monthly terms (1, 3, 6, 12 months) each desk or
-- cabin is offered on. Admin -> Masters -> Workspaces shows the four terms as separate
-- entries with an "On sale" tick, the same way Membership plans are switched on and off.
--
-- Shape: a JSON object keyed by WorkspaceId, whose value is the list of months still on
-- sale, e.g. {"9":[1,3,12],"11":[1,12]}. A workspace that is absent from the object has
-- all four terms on sale, so an empty object {} is exactly today's behaviour and the row
-- can be added safely before the screen is updated.
--
-- The page edits it through PUT /api/settings, so the row has to exist first and
-- IsEditableByAdmin must be 1 (the API refuses to save a non-editable key). It therefore
-- also shows on the Settings screen; the description says where to edit it.
-- Data only; safe to run more than once.
-- UAT runs with Database__SeedOnStartup=false, so the seeder will not add this row.
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261229000000_WorkspaceMonthlyTermsSetting.sql

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT N'Workspace.MonthlyTerms', N'{}', N'Booking', N'json',
       N'Monthly terms on sale per workspace. Edit them on Masters -> Workspaces, not here.', 1, 0, SYSUTCDATETIME(), 1, 0
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Workspace.MonthlyTerms');

SELECT SettingKey, SettingValue, SettingGroup, IsEditableByAdmin FROM MST_AppSetting WHERE SettingKey = N'Workspace.MonthlyTerms';
