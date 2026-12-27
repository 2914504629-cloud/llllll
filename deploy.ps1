# Run once from the extracted project. No system-wide configuration or server.
[CmdletBinding()]
param([string]$GhPath = "gh")
$ErrorActionPreference = "Stop"
$repo = "2914504629-cloud/llllll"
$here = $PSScriptRoot
$gh = (Get-Command -Name $GhPath -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$env:PATH = (Split-Path -Path $gh -Parent) + [IO.Path]::PathSeparator + $env:PATH
$env:GH_PROMPT_DISABLED = "1"
$env:GIT_TERMINAL_PROMPT = "0"
$env:GH_NO_UPDATE_NOTIFIER = "1"
function Invoke-DeskGit {
  & git -c credential.helper= -c 'credential.helper=!gh auth git-credential' @args
  if ($LASTEXITCODE -ne 0) { throw "Git command failed. No force push attempted." }
}
function Invoke-DeskHub {
  & $gh @args
  if ($LASTEXITCODE -ne 0) { throw "GitHub CLI command failed. Check gh auth status." }
}
$owner = Invoke-DeskHub api user --jq .login
if ($owner -ne '2914504629-cloud') { throw "Select the GitHub account 2914504629-cloud first." }
$dest = Join-Path ([IO.Path]::GetTempPath()) ("Sporttery-" + [guid]::NewGuid().ToString("N"))
Invoke-DeskGit clone --depth 1 --branch main "https://github.com/$repo.git" $dest
Push-Location -LiteralPath $dest
try {
  $files = @(".gitignore",".gitattributes","README_CLOUD.md","AGENTS.md","DESIGN.md","deploy.ps1",
     ".github/workflows/cloud_24x7_autopilot.yml",".github/workflows/cloud_feed_watch.yml",
     "cloud_engine/cloud_realtime_sniper.py","cloud_engine/odds.py","cloud_engine/decision.cjs","cloud_engine/test_decision.cjs","cloud_engine/fixture_board.py",
     "cloud_engine/team_aliases.json","cloud_engine/test_engine.py","cloud_engine/calendar_cache.py","docs/.nojekyll",
     "cloud_engine/form.py","cloud_engine/league_form.py","cloud_engine/backtest.py",
     ".github/workflows/history_replay.yml","cloud_engine/observations.py","cloud_engine/test_replay.py",
     "cloud_engine/history_store.py","cloud_engine/settlements.py","cloud_engine/ft_history.py","cloud_engine/bk_history.py",
     "cloud_engine/replay_ref.py","cloud_engine/replay_policy.py","cloud_engine/roll_day.cjs","cloud_engine/market_backtest.py",
     "docs/index.html","docs/football.html","docs/basketball.html","docs/sw.js","docs/manifest.json",
     "docs/football.webmanifest","docs/basketball.webmanifest","docs/icon.svg","docs/icon-192.png","docs/icon-512.png")
  foreach ($file in $files) {
    $target = Join-Path $dest $file
    New-Item -ItemType Directory -Path (Split-Path -Path $target -Parent) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $here $file) -Destination $target -Force
  }
  foreach ($live in @("cloud_engine/memory_vault.json","docs/daily_live_feed.json")) {
    if (-not (Test-Path -LiteralPath $live)) { Copy-Item -LiteralPath (Join-Path $here $live) -Destination $live }
  }
  Invoke-DeskGit rm --ignore-unmatch -- .github/workflows/omni_autopilot.yml cloud_engine/omni_autopilot_sniper.py
  Invoke-DeskGit add -A
  if (Invoke-DeskGit status --porcelain) {
    Invoke-DeskGit -c "user.name=$owner" -c "user.email=$owner@users.noreply.github.com" commit -m "Publish Sporttery Cloud OS"
    Invoke-DeskGit pull --rebase origin main
    Invoke-DeskGit push origin main
  }
  Invoke-DeskHub api -X PUT "repos/$repo/actions/permissions/workflow" -f default_workflow_permissions=write
  $timers = Invoke-DeskHub api "repos/$repo/environments" --paginate --jq '.environments[].name'
  if ($timers -notcontains 'sporttery-feed-window') {
    Invoke-DeskHub api -X PUT "repos/$repo/environments/sporttery-feed-window" -F wait_timer=10 --jq .name
  }
  $page = Invoke-DeskHub api "repos/$repo/pages" --jq '.source.branch + .source.path'
  if ($page -ne 'main/docs') { throw "Check Pages source before publishing." }
  $dispatch = Invoke-DeskHub workflow run cloud_24x7_autopilot.yml --ref main -R $repo
  Write-Output $dispatch
  if ("$dispatch" -match 'runs/([0-9]+)') { Invoke-DeskHub run watch $Matches[1] --exit-status -R $repo }
  Write-Output "https://2914504629-cloud.github.io/llllll/"
} finally {
  Pop-Location
  Write-Output "Deployment worktree: $dest"
}
