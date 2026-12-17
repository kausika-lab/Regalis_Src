# Run one SQL batch against the local Dev database and print the first result set.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File local-dev\q.ps1 -Sql "SELECT 1 AS n"
#
# Why this exists: sqlcmd cannot reach localhost\SQLEXPRESS on this machine (SQL Browser
# is off and the instance has no fixed TCP port), but System.Data.SqlClient connects over
# shared memory and works. -ExecutionPolicy Bypass is required; the default policy here
# refuses every .ps1.
#
# NOTE: $DataTable.Load() reads only the FIRST result set. Later statements in the batch
# still execute - put the SELECT you want to read first.
param(
  [Parameter(Mandatory = $true)][string]$Sql,
  [string]$Database = "RegalisWorkSpace_Dev",
  [string]$Server = "localhost\SQLEXPRESS"
)

if (-not $Database.EndsWith("_Dev")) { throw "q.ps1 is for local Dev databases only; refused $Database." }

$c = New-Object System.Data.SqlClient.SqlConnection "Server=$Server;Database=$Database;Integrated Security=True;TrustServerCertificate=True;Connect Timeout=15"
$c.Open()
try {
  $cmd = $c.CreateCommand(); $cmd.CommandText = $Sql; $cmd.CommandTimeout = 120
  $t = New-Object System.Data.DataTable
  $null = $t.Load($cmd.ExecuteReader())
  $t | Format-Table -AutoSize | Out-String -Width 400
} finally { $c.Dispose() }
