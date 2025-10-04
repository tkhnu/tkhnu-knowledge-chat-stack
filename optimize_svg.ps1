param(
  [Parameter(Mandatory=$true)]
  [string]$InputPath
)

# --- Setup & checks ---
if (-not (Test-Path -LiteralPath $InputPath)) {
  Write-Error "File not found: $InputPath"
  exit 1
}

$FullIn  = (Resolve-Path -LiteralPath $InputPath).Path
$Dir     = Split-Path -LiteralPath $FullIn
$Base    = [IO.Path]::GetFileNameWithoutExtension($FullIn)
$Backup  = Join-Path $Dir "$Base.backup.svg"
$Out     = Join-Path $Dir "$Base.min.svg"

# --- Backup ---
Copy-Item -LiteralPath $FullIn -Destination $Backup -Force
Write-Host "Backup created: $Backup"

# --- Tool detection ---
$HasScour    = $null -ne (Get-Command scour    -ErrorAction SilentlyContinue)
$HasSVGO     = $null -ne (Get-Command svgo     -ErrorAction SilentlyContinue)
$HasInkscape = $null -ne (Get-Command inkscape -ErrorAction SilentlyContinue)

$Current = $FullIn

# --- 1) Scour (optional but great if installed) ---
if ($HasScour) {
  Write-Host "Running Scour..."
  $tmp1 = Join-Path $Dir "$Base.tmp1.svg"
  & scour -i "$Current" -o "$tmp1" `
      --enable-id-stripping `
      --enable-comment-stripping `
      --remove-metadata `
      --strip-xml-prolog `
      --shorten-ids `
      --indent=none `
      --set-precision=3
  if (Test-Path -LiteralPath $tmp1) { $Current = $tmp1; Write-Host "Scour OK." }
} else {
  Write-Host "Scour not installed (optional). Install with: pip install scour"
}

# --- 2) SVGO v3 (multipass) ---
if ($HasSVGO) {
  Write-Host "Running SVGO..."
  $tmp2 = Join-Path $Dir "$Base.tmp2.svg"
  # v3 syntax: no --pretty flag; multipass is a boolean
  & svgo "$Current" -o "$tmp2" --multipass
  if (Test-Path -LiteralPath $tmp2) { $Current = $tmp2; Write-Host "SVGO OK." }
} else {
  Write-Host "SVGO not installed. Install with: npm install -g svgo"
}

# --- 3) Fallback: Inkscape plain SVG (if nothing changed) ---
if (($Current -eq $FullIn) -and $HasInkscape) {
  Write-Host "Using Inkscape fallback (export plain SVG)..."
  & inkscape "$Current" --export-plain-svg="$Out"
  if (Test-Path -LiteralPath $Out) { $Current = $Out; Write-Host "Inkscape export OK." }
}

# --- Finalize ---
if ($Current -ne $Out) { Copy-Item -LiteralPath $Current -Destination $Out -Force }

# --- Report sizes ---
function SizeKB($p){ if (Test-Path $p){ return [math]::Round((Get-Item $p).Length/1KB,2) } 0 }
$origKB  = SizeKB $Backup
$finalKB = SizeKB $Out
Write-Host ("Reduced from {0} KB to {1} KB" -f $origKB, $finalKB)
Write-Host ("Output: {0}" -f $Out)
