@echo off
REM Support & Contact on its own public page at /help (25 Dec 2026). Frontend only.
REM No API change, no migration, no MST_Menu row. Nothing is added to the member portal.
REM Re-running is safe: every edit reports "already done".
REM Undo: copy C:\inetpub\wwwroot\Regalis_backup_20261225_support_qr\* into frontend\
REM       and delete frontend\assets\SupportDeskPage-SQ1.js
setlocal
set FRONT=%~dp0frontend
set BACKUP=C:\inetpub\wwwroot\Regalis_backup_20261225_support_qr
robocopy "%FRONT%" "%BACKUP%" sw.js /NFL /NDL /NJH /NJS /NP
robocopy "%FRONT%\assets" "%BACKUP%\assets" index-DI5X4c9f.js /NFL /NDL /NJH /NJS /NP
if errorlevel 8 ( echo Backup failed. Nothing has been changed. & pause & exit /b 1 )
node "%~dp0deploy\support-qr\frontend\apply.mjs" "%FRONT%"
if errorlevel 1 ( echo Failed - see above. Restore %BACKUP% if needed. & pause & exit /b 1 )
echo DEPLOY OK.  Check https://<this site>/help before promoting.
pause
endlocal
