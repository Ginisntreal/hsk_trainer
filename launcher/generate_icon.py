"""
Tạo file icon chuẩn Windows đa kích thước (16, 32, 48, 256px) cho HSK_Trainer.exe
với nền đỏ thương hiệu và chữ Hán "汉" màu trắng sắc nét (dùng GDI+ có sẵn trên Windows).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ICON_PATH = BASE_DIR / "hsk_trainer.ico"

PS_SCRIPT = r'''
$OutPath = $env:HSK_ICON_OUT
Add-Type -AssemblyName System.Drawing

function New-IconPngBytes([int]$size) {
    $bmp = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $g.Clear([System.Drawing.Color]::Transparent)

    $pad = [Math]::Max(1, [int]($size * 0.04))
    $w = $size - ($pad * 2)
    $radius = [Math]::Max(3, [int]($size * 0.22))
    $rect = New-Object System.Drawing.Rectangle($pad, $pad, $w, $w)

    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = $radius * 2
    $path.AddArc($rect.X, $rect.Y, $d, $d, 180, 90)
    $path.AddArc($rect.Right - $d, $rect.Y, $d, $d, 270, 90)
    $path.AddArc($rect.Right - $d, $rect.Bottom - $d, $d, $d, 0, 90)
    $path.AddArc($rect.X, $rect.Bottom - $d, $d, $d, 90, 90)
    $path.CloseFigure()

    $c1 = [System.Drawing.Color]::FromArgb(255, 225, 29, 72)   # rose-600
    $c2 = [System.Drawing.Color]::FromArgb(255, 159, 18, 57)   # rose-800
    $brush = New-Object System.Drawing.Drawing2D.LinearGradientBrush($rect, $c1, $c2, 45.0)
    $g.FillPath($brush, $path)

    $fontSize = [float]($size * 0.54)
    $font = New-Object System.Drawing.Font("Microsoft YaHei", $fontSize, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $sf = New-Object System.Drawing.StringFormat
    $sf.Alignment = [System.Drawing.StringAlignment]::Center
    $sf.LineAlignment = [System.Drawing.StringAlignment]::Center
    $textRect = New-Object System.Drawing.RectangleF(0, [float]($size * 0.03), [float]$size, [float]$size)
    $g.DrawString([char]0x6C49, $font, [System.Drawing.Brushes]::White, $textRect, $sf)

    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $bytes = $ms.ToArray()

    $ms.Dispose(); $font.Dispose(); $brush.Dispose(); $path.Dispose(); $g.Dispose(); $bmp.Dispose()
    return ,$bytes
}

$sizes = @(16, 32, 48, 256)
$images = @()
foreach ($s in $sizes) {
    $images += ,@{ Size = $s; Data = (New-IconPngBytes $s) }
}

$fs = [System.IO.File]::Create($OutPath)
$bw = New-Object System.IO.BinaryWriter($fs)

# ICONDIR header (6 bytes)
$bw.Write([uint16]0)               # Reserved
$bw.Write([uint16]1)               # Type: 1 = ICO
$bw.Write([uint16]$images.Count)   # Image count

$offset = 6 + (16 * $images.Count)
foreach ($img in $images) {
    $dim = if ($img.Size -ge 256) { [byte]0 } else { [byte]$img.Size }
    $bw.Write($dim)                       # Width
    $bw.Write($dim)                       # Height
    $bw.Write([byte]0)                    # ColorCount
    $bw.Write([byte]0)                    # Reserved
    $bw.Write([uint16]1)                  # Planes
    $bw.Write([uint16]32)                 # BitCount
    $bw.Write([uint32]$img.Data.Length)   # BytesInRes
    $bw.Write([uint32]$offset)            # ImageOffset
    $offset += $img.Data.Length
}
foreach ($img in $images) {
    $bw.Write($img.Data)
}

$bw.Flush(); $bw.Dispose(); $fs.Dispose()
Write-Output "Generated icon: $OutPath"
'''


def generate_icon(output_path: Path = ICON_PATH) -> Path:
    import os

    output_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["HSK_ICON_OUT"] = str(output_path)
    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            PS_SCRIPT,
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Không thể tạo icon: {proc.stderr or proc.stdout}")
    print(proc.stdout.strip())
    return output_path


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ICON_PATH
    generate_icon(out)
