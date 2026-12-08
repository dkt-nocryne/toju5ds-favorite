# Build the release exe as dist/5ds_FAV_<version>.exe (version from Cargo.toml).
# A short target directory avoids MAX_PATH failures in deep folders.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR = Join-Path $env:TEMP 'toju5ds-fav-target' }
Push-Location $here
try {
    cargo test --release; if ($LASTEXITCODE -ne 0) { throw "tests failed" }
    cargo build --release; if ($LASTEXITCODE -ne 0) { throw "build failed" }
    $version = (Select-String -Path Cargo.toml -Pattern '^version = "([0-9.]+)"').Matches[0].Groups[1].Value -replace '(\.0)+$', ''
    $dist = Join-Path $here '..\dist'
    New-Item -ItemType Directory -Force $dist | Out-Null
    $exe = Join-Path $dist "5ds_FAV_$version.exe"
    Copy-Item (Join-Path $env:CARGO_TARGET_DIR 'release\toju5ds_fav.exe') $exe -Force
    & $exe --self-test; if ($LASTEXITCODE -ne 0) { throw "self-test failed: $LASTEXITCODE" }
    (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower() + "  " + (Split-Path -Leaf $exe)
} finally { Pop-Location }
