$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$runtime = Join-Path $root 'runtime'
$bundle = Join-Path $runtime 'ComfyUI_windows_portable'
$model = Join-Path $bundle 'ComfyUI\models\checkpoints\sd_xl_base_1.0.safetensors'
$stamp = Join-Path $runtime 'ready.txt'
$archiveUrl = 'https://github.com/Comfy-Org/ComfyUI/releases/download/v0.46.0/ComfyUI_windows_portable_nvidia_cu126.7z'
$archiveHash = '06ef2069702a7d7db7262e29a70ec524207f86c7bc4212f9dfcb7c977bf3e9ed'
$unpackerUrl = 'https://github.com/ip7z/7zip/releases/download/26.06/7zr.exe'
$unpackerHash = 'e80db2dad715a6c5adabe292d31ed54e11f4e9b99ca349827b50573b175891bc'
$modelUrl = 'https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors'
$modelHash = '31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b'
function Same-Hash([string]$Path, [string]$Digest) {
    if (-not [IO.File]::Exists($Path)) { return $false }
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') -ieq $Digest) }
    finally { $stream.Dispose(); $sha.Dispose() }
}
function Get-Verified([string]$Url, [string]$Final, [string]$Digest) {
    if (Same-Hash $Final $Digest) { return }
    if (Test-Path -LiteralPath $Final) { throw "Unexpected file at $Final. Move it out, then rerun Setup; it was not overwritten." }
    $partial = "$Final.partial"
    if (-not (Same-Hash $partial $Digest)) {
        Write-Host "Downloading $([IO.Path]::GetFileName($Final)). Rerun Setup to resume an interrupted download."
        & curl.exe --fail --show-error --progress-bar --connect-timeout 30 --speed-time 60 --speed-limit 1024 --location --proto '=https' --proto-redir '=https' --retry 2 --continue-at - --output $partial $Url
        if ($LASTEXITCODE -ne 0 -and -not (Same-Hash $partial $Digest)) {
            if ($LASTEXITCODE -in 22,33,36) {
                throw "Download failed or could not resume. If retrying produces the same error, rename $partial and retry from zero."
            }
            throw "Download interrupted (curl exit $LASTEXITCODE). Rerun Setup to resume."
        }
        if (-not (Same-Hash $partial $Digest)) { throw "Download failed the integrity check. Rename $partial and run Setup again. No unverified file was used." }
    }
    Move-Item -LiteralPath $partial -Destination $Final
}
try {
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'This package requires 64-bit Windows on Intel or AMD.' }
    $gpus = @(Get-CimInstance Win32_VideoController | Where-Object Name -Match 'NVIDIA')
    if (-not $gpus) { throw 'Windows could not see an NVIDIA GPU. Turn off Eco/iGPU-only mode or update the driver, then try again.' }
    Get-Command curl.exe -ErrorAction Stop | Out-Null
    [void][IO.Directory]::CreateDirectory($runtime)
    $lock = [IO.File]::Open((Join-Path $runtime '.setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    try {
        if ((Test-Path -LiteralPath $stamp -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $bundle 'python_embeded\python.exe') -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $bundle 'ComfyUI\main.py') -PathType Leaf) -and (Same-Hash $model $modelHash)) {
            Write-Host 'Already installed and model verified.'; exit 0
        }
        if (-not (Test-Path -LiteralPath (Join-Path $bundle 'python_embeded\python.exe') -PathType Leaf)) {
            $archive = Join-Path $runtime 'comfyui-v0.46.0-cu126.7z'
            $free = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($root)).AvailableFreeSpace
            if (Test-Path -LiteralPath $archive -PathType Leaf) {
                if ($free -lt 8GB) { throw 'Free at least 8 GB to unpack the existing renderer download. Keep the downloaded archive.' }
            } elseif ($free -lt 20GB) {
                throw 'Free 20 GB on this drive for first-time setup.'
            }
            Get-Verified $archiveUrl $archive $archiveHash
            $unpacker = Join-Path $runtime '7zr-26.06.exe'
            Get-Verified $unpackerUrl $unpacker $unpackerHash
            $stage = Join-Path $runtime ('extract-' + [guid]::NewGuid().ToString('N'))
            [void][IO.Directory]::CreateDirectory($stage)
            try {
                Write-Host 'Unpacking the verified NVIDIA runtime with portable 7-Zip...'
                & $unpacker x -y -bd -bb0 -bso0 -bsp0 "-o$stage" $archive
                if ($LASTEXITCODE -ne 0) { throw "Renderer extraction failed (7-Zip exit $LASTEXITCODE). The archive was kept; rerun Setup after checking available disk space." }
                $source = Join-Path $stage 'ComfyUI_windows_portable'
                if (-not (Test-Path -LiteralPath (Join-Path $source 'python_embeded\python.exe')) -or
                    -not (Test-Path -LiteralPath (Join-Path $source 'ComfyUI\main.py'))) { throw 'The archive did not contain the expected portable program.' }
                if (Test-Path -LiteralPath $bundle) { throw "Unexpected runtime folder at $bundle. Rename that folder and rerun Setup." }
                Move-Item -LiteralPath $source -Destination $bundle
            } finally {
                Remove-Item -LiteralPath $stage -Recurse -ErrorAction SilentlyContinue
            }
            Remove-Item -LiteralPath $archive
        }
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $model))
        if (-not (Test-Path -LiteralPath "$model.partial") -and -not (Test-Path -LiteralPath $model) -and
            [IO.DriveInfo]::new([IO.Path]::GetPathRoot($root)).AvailableFreeSpace -lt 7GB) { throw 'Free at least 7 GB for the model download.' }
        Get-Verified $modelUrl $model $modelHash
        [IO.File]::WriteAllText($stamp, 'comfy-v0.46.0-cu126 / sdxl-base-1.0')
    } finally { $lock.Dispose() }
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
