# Creates .env with freshly generated random tokens and prints the token to sign in with.
# Usage (from the repository root):  powershell -ExecutionPolicy Bypass -File scripts/init-env.ps1
$ErrorActionPreference = "Stop"
if (Test-Path .env) { Write-Host ".env already exists - not touching it. Delete it first to generate a new one."; exit 1 }
function New-Token { $b = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); ([Convert]::ToBase64String($b)).TrimEnd('=').Replace('+','a').Replace('/','b') }
$admin = New-Token; $admin2 = New-Token; $eng = New-Token; $view = New-Token; $db = New-Token
(Get-Content .env.example) |
  ForEach-Object {
    $_ -replace '^QA_ATLAS_TOKENS=.*', "QA_ATLAS_TOKENS=admin:$admin,admin:$admin2,engineer:$eng,viewer:$view" `
       -replace '^POSTGRES_PASSWORD=.*', "POSTGRES_PASSWORD=$db"
  } | Set-Content .env -Encoding ascii
Write-Host ""
Write-Host ".env created."
Write-Host "Sign-in token (role admin):  $admin"
Write-Host "Other roles are in .env:      engineer = $eng   viewer = $view"
