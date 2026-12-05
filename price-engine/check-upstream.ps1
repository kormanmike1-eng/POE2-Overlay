# Called only by the scheduled release workflow. No changes to the approved pin
# are committed unless the full build succeeds.
$ErrorActionPreference = 'Stop'
$pinFile = 'price-engine-pin.json'
$current = Get-Content -LiteralPath $pinFile -Raw | ConvertFrom-Json
if ([string]$current.tag -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$' -or [string]$current.commit -cnotmatch '^[a-f0-9]{40}$') { throw 'Invalid current pricing pin.' }
$raw = gh api repos/Kvan7/Exiled-Exchange-2/releases/latest
if ($LASTEXITCODE -ne 0) { throw 'Cannot check upstream releases.' }
$release = $raw | ConvertFrom-Json
$tag = [string]$release.tag_name
if ($release.draft -or $release.prerelease -or $tag -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Unsupported upstream release format.' }
if ([version]$tag.Substring(1) -le [version]$current.tag.Substring(1)) {
 # Retry a previously built version if its version commit succeeded but publishing failed.
 $latest = gh release list --repo $env:GITHUB_REPOSITORY --limit 100 --json tagName --jq '.[].tagName'
 if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect Yogiz releases.' }
 $published = 0
 foreach ($t in $latest) { if ($t -match '^v(\d+)$') { $published = [Math]::Max($published,[int]$Matches[1]) } }
 $version = [regex]::Match((Get-Content updater.py -Raw),'(?m)^VERSION=(\d+)\s*$')
 if (!$version.Success) { throw 'Missing Yogiz version.' }
 if ([int]$version.Groups[1].Value -le $published) {
  'SKIP_BUILD=true' >> $env:GITHUB_ENV
  Write-Host "No newer stable pricing release. Current: $($current.tag); upstream: $tag."
 } else { Write-Host 'Retrying an unpublished Yogiz version.' }
 return
}
$refs = git ls-remote --tags https://github.com/Kvan7/Exiled-Exchange-2.git "refs/tags/$tag" "refs/tags/$tag^{}"
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve upstream release tag.' }
$direct = $null; $peeled = $null
foreach ($line in $refs) {
 $fields = $line -split "\s+",2
 if ($fields.Count -ne 2 -or $fields[0] -cnotmatch '^[a-f0-9]{40}$') { throw 'Invalid upstream tag reference.' }
 if ($fields[1] -ceq "refs/tags/$tag") { $direct = $fields[0] }
 if ($fields[1] -ceq "refs/tags/$tag^{}") { $peeled = $fields[0] }
}
$commit = if ($peeled) { $peeled } else { $direct }
if (!$commit) { throw 'Upstream release tag not found.' }
@{tag=$tag;commit=$commit} | ConvertTo-Json | Set-Content -LiteralPath $pinFile -Encoding utf8
Write-Host "Testing upstream pricing release $tag at $commit."
