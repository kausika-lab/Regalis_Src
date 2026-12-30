-- Removes Workspace.MonthlyTerms. Every desk and cabin goes back to being offered on all
-- four monthly terms, which is what the screen shows when the row is absent.
-- Safe to run more than once.
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261229000000_WorkspaceMonthlyTermsSetting_Rollback.sql

DELETE FROM MST_AppSetting WHERE SettingKey = N'Workspace.MonthlyTerms';

SELECT COUNT(*) AS RowsLeft FROM MST_AppSetting WHERE SettingKey = N'Workspace.MonthlyTerms';
