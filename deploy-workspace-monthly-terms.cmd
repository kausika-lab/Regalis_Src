@echo off
REM Monthly terms as separate options on the admin Workspaces screen (29 Dec 2026).
REM Each of 1, 3, 6 and 12 months gets its own "On sale" tick, like Membership plans.
REM Frontend only - no API change.
REM
REM RUN THE MIGRATION FIRST, or saving fails with a toast:
REM   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b ^
REM     -i db\migrations\20261229000000_WorkspaceMonthlyTermsSetting.sql
REM
REM Re-running is safe: every edit reports "already done".
REM Undo: copy C:\inetpub\wwwroot\Regalis_backup_20261229_workspace_terms\* into frontend\
REM       and run the _Rollback.sql beside the migration.
setlocal
set FRONT=%~dp0frontend
set BACKUP=C:\inetpub\wwwroot\Regalis_backup_20261229_workspace_terms
robocopy "%FRONT%" "%BACKUP%" sw.js /NFL /NDL /NJH /NJS /NP
robocopy "%FRONT%\assets" "%BACKUP%\assets" WorkspacesPage-WC2.js /NFL /NDL /NJH /NJS /NP
if errorlevel 8 ( echo Backup failed. Nothing has been changed. & pause & exit /b 1 )
node "%~dp0deploy\workspace-monthly-terms\frontend\apply.mjs" "%FRONT%"
if errorlevel 1 ( echo Failed - see above. Restore %BACKUP% if needed. & pause & exit /b 1 )
echo DEPLOY OK.  Sign in as an admin and open Workspaces - Desks to check the ticks.
pause
endlocal
