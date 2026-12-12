$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$source = Join-Path $env:RUNNER_TEMP 'yogiz-price-upstream'
$manifest = Get-Content -LiteralPath (Join-Path $repo 'price-engine-pin.json') -Raw | ConvertFrom-Json
$tag = [string]$manifest.tag
$pin = [string]$manifest.commit
if ($tag -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$' -or $pin -cnotmatch '^[a-f0-9]{40}$') { throw 'Invalid price engine pin.' }
$engineName = "price-engine-$tag-$($pin.Substring(0,8))-y3"
function Check-Native($name) { if ($LASTEXITCODE -ne 0) { throw "$name failed ($LASTEXITCODE)" } }
git clone --depth 1 --branch $tag https://github.com/Kvan7/Exiled-Exchange-2.git $source
Check-Native 'Upstream checkout'
$actual = (git -C $source rev-parse HEAD).Trim()
Check-Native 'Upstream revision'
if ($actual -ne $pin) { throw 'Upstream tag does not match pinned commit.' }
python (Join-Path $PSScriptRoot 'patch_upstream.py') $source
Check-Native 'Source adaptation'
Push-Location (Join-Path $source 'renderer')
try {
 npm ci
 Check-Native 'Renderer dependencies'
 $scripts = (Get-Content -LiteralPath 'package.json' -Raw | ConvertFrom-Json).scripts
 if ($scripts.PSObject.Properties.Name -contains 'make-index-files') {
  npm run make-index-files
  Check-Native 'Renderer indexes'
 } elseif (!(Test-Path -LiteralPath 'src/assets/vite-plugin-make-indexes.ts')) {
  throw 'Unsupported upstream renderer index generation process.'
 }
 npm run build
 Check-Native 'Renderer build'
} finally { Pop-Location }
Push-Location (Join-Path $source 'main')
try {
 npm ci
 Check-Native 'Host dependencies'
 npm run build
 Check-Native 'Host build'
 $env:CSC_IDENTITY_AUTO_DISCOVERY = 'false'
 npm run package -- --win --x64 --dir --publish never
 Check-Native 'Windows price engine package'
} finally { Pop-Location }
$engine = Join-Path $source 'main/dist/win-unpacked'
$exe = Join-Path $engine 'Yogiz POE2 Overlay Price Checker.exe'
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Missing bundled price engine executable.' }
Copy-Item -LiteralPath (Join-Path $source 'LICENSE') -Destination (Join-Path $engine 'UPSTREAM-MIT-LICENSE.txt')
@"
Yogiz POE2 Overlay Price Checker
Based on Exiled Exchange 2 $tag
Source: https://github.com/Kvan7/Exiled-Exchange-2/tree/$pin
Integration modifications: https://github.com/kormanmike1-eng/POE2-Overlay/tree/main/price-engine
Upstream copyright and license: UPSTREAM-MIT-LICENSE.txt
"@ | Set-Content -LiteralPath (Join-Path $engine 'UPSTREAM-NOTICE.txt') -Encoding utf8
Compress-Archive -Path (Join-Path $engine '*') -DestinationPath (Join-Path $repo ($engineName+'.zip')) -Force
