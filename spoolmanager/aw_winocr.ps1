# AnyWatch – Texterkennung unter Windows 10/11 (eingebaute Windows.Media.Ocr, keine Installation nötig)
# Aufruf: powershell -NoProfile -ExecutionPolicy Bypass -File aw_winocr.ps1 <bild> <grad 0|90|180|270>
param([string]$Path, [int]$Deg = 0)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $null = $task.Wait(-1); $task.Result }
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path $Path).Path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$tf = New-Object Windows.Graphics.Imaging.BitmapTransform
$rot = @{0 = 'None'; 90 = 'Clockwise90Degrees'; 180 = 'Clockwise180Degrees'; 270 = 'Clockwise270Degrees'}[$Deg]
$tf.Rotation = [Windows.Graphics.Imaging.BitmapRotation]::$rot
# Große Handyfotos verkleinern (OCR-Grenze ~ 10000 px, schneller)
$max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$w = $dec.PixelWidth; $h = $dec.PixelHeight; $sc = [Math]::Min(1.0, [double]$max / [Math]::Max($w, $h))
if ($sc -lt 1.0) { $tf.ScaledWidth = [uint32]($w * $sc); $tf.ScaledHeight = [uint32]($h * $sc) }
$bmp = Await ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
        [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $tf,
        [Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,
        [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $eng) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language 'en-US')) }
if ($null -eq $eng) { Write-Error 'keine OCR-Sprache'; exit 2 }
$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$lines = @($res.Lines | ForEach-Object { $_.Text })
ConvertTo-Json -InputObject $lines -Compress
