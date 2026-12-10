# Captures the app's window, title bar included, centred on a 1920x1080 canvas (Microsoft Store screenshot size).
# Used by windows-screenshots.mjs:  capture-window.ps1 -ProcessId <pid> -Out <file.png>
param([Parameter(Mandatory)][int]$ProcessId, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class Win {
  public delegate bool EnumProc(IntPtr hwnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc proc, IntPtr lParam);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd, int cmd);
  [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr hwnd, int attr, out RECT rect, int size);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  public static IntPtr Find(uint pid, string title) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h, l) => {
      uint p; GetWindowThreadProcessId(h, out p);
      var text = new StringBuilder(256); GetWindowText(h, text, 256);
      if (p == pid && IsWindowVisible(h) && text.ToString() == title) { found = h; return false; }
      return true;
    }, IntPtr.Zero);
    return found;
  }
}
"@

$hwnd = [Win]::Find([uint32]$ProcessId, "Ferry")
if ($hwnd -eq [IntPtr]::Zero) { throw "no visible Ferry window for process $ProcessId" }

# 1600x940 when the screen allows, centred, on top of everything else.
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$w = [Math]::Min(1600, $screen.Width - 40); $h = [Math]::Min(940, $screen.Height - 60)
[Win]::ShowWindow($hwnd, 9) | Out-Null  # SW_RESTORE
[Win]::SetWindowPos($hwnd, [IntPtr](-1), [int](($screen.Width - $w) / 2), [int](($screen.Height - $h) / 2), $w, $h, 0x40) | Out-Null
[Win]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Milliseconds 1500

# The visible frame, without the invisible resize borders (DWMWA_EXTENDED_FRAME_BOUNDS).
$rect = New-Object Win+RECT
[Win]::DwmGetWindowAttribute($hwnd, 9, [ref]$rect, [System.Runtime.InteropServices.Marshal]::SizeOf($rect)) | Out-Null
$cw = $rect.Right - $rect.Left; $ch = $rect.Bottom - $rect.Top
$window = New-Object System.Drawing.Bitmap $cw, $ch
$g = [System.Drawing.Graphics]::FromImage($window)
$g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size $cw, $ch))
$g.Dispose()

$canvas = New-Object System.Drawing.Bitmap 1920, 1080
$g = [System.Drawing.Graphics]::FromImage($canvas)
$g.Clear([System.Drawing.ColorTranslator]::FromHtml("#E9EDF2"))
$scale = [Math]::Min(1, [Math]::Min(1800 / $cw, 1000 / $ch))
if ($cw -lt 1366 -or $ch -lt 768) { $scale = [Math]::Min(1800 / $cw, 1000 / $ch) }  # small screen: scale up
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$dw = [int]($cw * $scale); $dh = [int]($ch * $scale)
$g.DrawImage($window, [int]((1920 - $dw) / 2), [int]((1080 - $dh) / 2), $dw, $dh)
$g.Dispose()
$canvas.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
"captured $Out (window ${cw}x${ch}, screen $($screen.Width)x$($screen.Height))"
