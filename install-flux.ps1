$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot 'runtime'
$bundle = Join-Path $runtime 'ComfyUI_windows_portable'
$models = Join-Path $bundle 'ComfyUI\models'
$comfy = 'https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/5b3abca5c0dc1ecd4eaf3340868d09063fc1c965/split_files'
$bfl = 'https://huggingface.co/black-forest-labs/FLUX.2-klein-base-4b-fp8/resolve/103db268c10d4d3921101b46057671f9ac460da6'
$assets = @(
    @{ Path = 'diffusion_models/flux-2-klein-base-4b-fp8.safetensors'; Url = "$bfl/flux-2-klein-base-4b-fp8.safetensors"; Bytes = 4089498488L; Hash = '44bab3a86fe98b85d21dd2a4729ebdc3ae51fb8a39f76e457e18c724219e6840' },
    @{ Path = 'text_encoders/qwen_3_4b.safetensors'; Url = "$comfy/text_encoders/qwen_3_4b.safetensors"; Bytes = 8044982048L; Hash = '6c671498573ac2f7a5501502ccce8d2b08ea6ca2f661c458e708f36b36edfc5a' },
    @{ Path = 'vae/flux2-vae.safetensors'; Url = "$comfy/vae/flux2-vae.safetensors"; Bytes = 336211292L; Hash = '868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3' }
)

function Get-AssetFile([string]$Path) {
    if (!(Test-Path -LiteralPath $Path)) { return $null }
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular file at $Path. It was not changed."
    }
    return $item
}

function Confirm-Asset([string]$Path, $Asset) {
    $item = Get-AssetFile $Path
    if (!$item -or $item.Length -ne $Asset.Bytes) { return $false }
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') -ieq $Asset.Hash }
    finally { $stream.Dispose(); $sha.Dispose() }
}

$setupLock = $null
$appLock = $null
try {
    if (!(Test-Path -LiteralPath (Join-Path $runtime 'ready.txt') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $bundle 'python_embeded\python.exe') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $bundle 'ComfyUI\main.py') -PathType Leaf)) {
        throw 'First finish Setup ImageGen.cmd in this same folder. Existing downloads will be kept.'
    }
    try {
        $setupLock = [IO.File]::Open((Join-Path $runtime '.setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
        $appLock = [IO.File]::Open((Join-Path $runtime '.app.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch [IO.IOException] {
        throw 'Close ImageGen with Ctrl+C in its launcher and let any other Setup window finish, then try again.'
    }
    $pending = @()
    $bytesRemaining = 0L
    foreach ($asset in $assets) {
        $destination = Join-Path $models $asset.Path
        if (Get-AssetFile $destination) {
            if (!(Confirm-Asset $destination $asset)) {
                throw "A different file already exists at $destination. To install this exact model, move that file elsewhere and try again. It was not overwritten."
            }
            Write-Host "Verified existing $($asset.Path); kept without downloading."
            continue
        }
        $partial = "$destination.partial"
        $part = Get-AssetFile $partial
        $have = if ($part) { $part.Length } else { 0L }
        if ($have -ge $asset.Bytes -and !(Confirm-Asset $partial $asset)) {
            throw "The existing partial file at $partial does not match the required file. It was kept; move it elsewhere if you want to start that file over."
        }
        $pending += @{ Final = $destination; Partial = $partial; Asset = $asset; Have = $have }
        $bytesRemaining += $asset.Bytes - $have
    }
    if ($bytesRemaining -gt 0) {
        $available = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($runtime)).AvailableFreeSpace
        if ($available -lt $bytesRemaining) {
            throw "Not enough free space for the remaining $bytesRemaining bytes. Installed and partial files were kept."
        }
        Get-Command curl.exe -ErrorAction Stop | Out-Null
        Write-Host ("Downloading only the missing {0:N2} GB of FLUX model files." -f ($bytesRemaining / 1e9))
    }
    foreach ($item in $pending) {
        $final = $item.Final
        $partial = $item.Partial
        $asset = $item.Asset
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $final))
        if ($item.Have -lt $asset.Bytes) {
            Write-Host "Downloading $($asset.Path). Run this installer again to resume if interrupted."
            & curl.exe --fail --show-error --progress-bar --connect-timeout 30 --speed-time 60 --speed-limit 1024 --location --proto '=https' --proto-redir '=https' --retry 2 --continue-at - --output $partial $asset.Url
            if ($LASTEXITCODE -ne 0 -and !(Confirm-Asset $partial $asset)) {
                throw "Download interrupted or could not resume (curl exit $LASTEXITCODE). For a persistent resume error, move only $partial aside and run this installer again. Other files were kept."
            }
            if (!(Confirm-Asset $partial $asset)) {
                throw "Download failed verification. Move only $partial aside and run this installer again. No unverified file was installed."
            }
        }
        [IO.File]::Move($partial, $final)
    }
    Write-Host 'FLUX files are verified. Reopen ImageGen and choose FLUX.2 Klein 4B, or keep using SDXL.'
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
} finally {
    if ($appLock) { $appLock.Dispose() }
    if ($setupLock) { $setupLock.Dispose() }
}
