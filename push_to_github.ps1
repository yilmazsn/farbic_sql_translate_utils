# One-off helper: sign in to GitHub with the GitHub CLI and push the feature branch.
# Run from a normal PowerShell window:  .\push_to_github.ps1
$ErrorActionPreference = "Stop"
$gh = Join-Path $env:LOCALAPPDATA "gh-cli\bin\gh.exe"
Set-Location $PSScriptRoot

& $gh auth status 2>$null
if ($LASTEXITCODE -ne 0) {
    & $gh auth login --hostname github.com --git-protocol https --web
}
& $gh auth setup-git --hostname github.com

# bypass the global AWS CodeCommit credential helper for this push only
git -c credential.helper= -c "credential.https://github.com.helper=!'$($gh -replace '\\','/')' auth git-credential" `
    push -u origin feature/sql-translator
