<#
.SYNOPSIS
Render correctly shaped Devanagari and Latin text to transparent PNGs and 3D-ready outlines.

.DESCRIPTION
Unity's TextMeshPro cannot shape Devanagari conjuncts and vowel signs. This script uses the
Windows WPF text stack, which shapes Indic scripts, to produce:
  <id>.png            white text on transparent background (straight alpha), padded
  <id>.outline.json   overlap-free, flattened outline polygons in em units (+y up), for extrusion
  text_metrics.json   pixel size, ink bounds and baseline of every rendered item

The spec is JSON: { "fontRoot": "...", "output": "...", "items": [ { "id", "text", "font",
"weight", "size", "png", "outline", "lineHeight", "maxWidth", "align" } ] }.
"font" is "<folder>/#<Family Name>" under fontRoot, e.g. "RozhaOne/#Rozha One".

.EXAMPLE
powershell -NoProfile -File Production/tools/render_text.ps1 -Spec Production/Series/Intro/intro_text.json
#>
param(
    [Parameter(Mandatory = $true)][string]$Spec
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationCore, PresentationFramework, WindowsBase

$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$specPath = (Resolve-Path $Spec).Path
$config = Get-Content -LiteralPath $specPath -Raw -Encoding UTF8 | ConvertFrom-Json
$fontRoot = Join-Path $root $config.fontRoot
$output = Join-Path $root $config.output
New-Item -ItemType Directory -Force -Path $output | Out-Null

$culture = [Globalization.CultureInfo]::GetCultureInfo('hi-IN')
$fontBase = New-Object Uri ((Resolve-Path $fontRoot).Path.TrimEnd('\') + '\')
$metrics = [ordered]@{}

function Get-Weight([string]$name) {
    if (-not $name) { return [Windows.FontWeights]::Normal }
    return ([Windows.FontWeightConverter]::new()).ConvertFromString($name)
}

foreach ($item in $config.items) {
    $familyName = './' + $item.font
    $family = New-Object Windows.Media.FontFamily -ArgumentList $fontBase, $familyName
    $typeface = New-Object Windows.Media.Typeface($family, [Windows.FontStyles]::Normal, (Get-Weight $item.weight), [Windows.FontStretches]::Normal)
    $glyphTypeface = $null
    if (-not $typeface.TryGetGlyphTypeface([ref]$glyphTypeface)) {
        throw "Font '$($item.font)' was not found under $fontRoot"
    }
    $size = [double]$item.size
    $text = New-Object Windows.Media.FormattedText($item.text, $culture, [Windows.FlowDirection]::LeftToRight,
        $typeface, $size, [Windows.Media.Brushes]::White, 1.0)
    if ($item.lineHeight) { $text.LineHeight = [double]$item.lineHeight * $size }
    if ($item.maxWidth) { $text.MaxTextWidth = [double]$item.maxWidth }
    switch ($item.align) {
        'center' { $text.TextAlignment = [Windows.TextAlignment]::Center }
        'right' { $text.TextAlignment = [Windows.TextAlignment]::Right }
        default { $text.TextAlignment = [Windows.TextAlignment]::Left }
    }

    $geometry = $text.BuildGeometry((New-Object Windows.Point(0, 0)))
    $ink = $geometry.Bounds
    $pad = [Math]::Ceiling($size * 0.12)
    $entry = [ordered]@{
        text = $item.text; font = $item.font; size = $size
        baseline = $text.Baseline; layoutWidth = $text.WidthIncludingTrailingWhitespace; layoutHeight = $text.Height
        ink = @($ink.X, $ink.Y, $ink.Width, $ink.Height)
    }

    if ($item.png -ne $false) {
        $w = [int][Math]::Ceiling($ink.Width + 2 * $pad)
        $h = [int][Math]::Ceiling($ink.Height + 2 * $pad)
        $visual = New-Object Windows.Media.DrawingVisual
        $dc = $visual.RenderOpen()
        $dc.PushTransform((New-Object Windows.Media.TranslateTransform(($pad - $ink.X), ($pad - $ink.Y))))
        $dc.DrawGeometry([Windows.Media.Brushes]::White, $null, $geometry)
        $dc.Pop()
        $dc.Close()
        $bitmap = New-Object Windows.Media.Imaging.RenderTargetBitmap($w, $h, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
        $bitmap.Render($visual)
        $straight = New-Object Windows.Media.Imaging.FormatConvertedBitmap($bitmap, [Windows.Media.PixelFormats]::Bgra32, $null, 0)
        $encoder = New-Object Windows.Media.Imaging.PngBitmapEncoder
        $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($straight))
        $file = [IO.File]::Create((Join-Path $output "$($item.id).png"))
        try { $encoder.Save($file) } finally { $file.Dispose() }
        $entry.png = @($w, $h, $pad)
    }

    if ($item.outline) {
        $tolerance = $size * 0.0015
        $outlined = $geometry.GetOutlinedPathGeometry($tolerance, [Windows.Media.ToleranceType]::Absolute)
        $flat = $outlined.GetFlattenedPathGeometry($tolerance, [Windows.Media.ToleranceType]::Absolute)
        $loops = New-Object System.Collections.ArrayList
        foreach ($figure in $flat.Figures) {
            $points = New-Object System.Collections.ArrayList
            [void]$points.Add(@([Math]::Round($figure.StartPoint.X / $size, 5), [Math]::Round(-$figure.StartPoint.Y / $size, 5)))
            foreach ($segment in $figure.Segments) {
                $segmentPoints = if ($segment -is [Windows.Media.PolyLineSegment]) { $segment.Points } elseif ($segment -is [Windows.Media.LineSegment]) { @($segment.Point) } else { throw "Unexpected segment $($segment.GetType().Name)" }
                foreach ($p in $segmentPoints) { [void]$points.Add(@([Math]::Round($p.X / $size, 5), [Math]::Round(-$p.Y / $size, 5))) }
            }
            if ($points.Count -ge 3) { [void]$loops.Add($points) }
        }
        $outlineJson = [ordered]@{ id = $item.id; text = $item.text; units = 'em, +y up, baseline at y = -baseline/size'; baseline = $text.Baseline / $size; loops = $loops }
        [IO.File]::WriteAllText((Join-Path $output "$($item.id).outline.json"), ($outlineJson | ConvertTo-Json -Depth 6 -Compress), (New-Object Text.UTF8Encoding($false)))
        $entry.outlineLoops = $loops.Count
    }
    $metrics[$item.id] = $entry
    Write-Host "rendered $($item.id)"
}

[IO.File]::WriteAllText((Join-Path $output 'text_metrics.json'), ($metrics | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding($false)))
