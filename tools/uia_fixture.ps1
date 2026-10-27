# FastUse UIA fixture: a tiny WinForms window used by p292_win_uia.py --selftest.
# Shows a textbox, two buttons, a checkbox and a status label; every control is
# named so UI Automation can drive it without touching the physical cursor.
param([switch]$NoActivate)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$sig = @'
using System;
using System.Runtime.InteropServices;
public class Win32Fg {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
}
'@
Add-Type -TypeDefinition $sig -ErrorAction SilentlyContinue

$prev = [Win32Fg]::GetForegroundWindow()

$form = New-Object System.Windows.Forms.Form
$form.Text = 'FastUse UIA Fixture'
$form.Width = 460
$form.Height = 300
$form.StartPosition = 'CenterScreen'

$lbl = New-Object System.Windows.Forms.Label
$lbl.Name = 'lbl'
$lbl.Text = 'Idle'
$lbl.Location = New-Object System.Drawing.Point(20, 15)
$lbl.AutoSize = $true

$txt = New-Object System.Windows.Forms.TextBox
$txt.Name = 'txt'
$txt.Location = New-Object System.Drawing.Point(20, 45)
$txt.Width = 400

$chk = New-Object System.Windows.Forms.CheckBox
$chk.Name = 'chk'
$chk.Text = 'Flag'
$chk.Location = New-Object System.Drawing.Point(20, 80)
$chk.AutoSize = $true

$btnA = New-Object System.Windows.Forms.Button
$btnA.Name = 'btnA'
$btnA.Text = 'Set A'
$btnA.Location = New-Object System.Drawing.Point(20, 120)
$btnA.Width = 100
$btnA.Add_Click({ $lbl.Text = 'Done A'; $txt.Text = 'A' })

$btnB = New-Object System.Windows.Forms.Button
$btnB.Name = 'btnB'
$btnB.Text = 'Set B'
$btnB.Location = New-Object System.Drawing.Point(140, 120)
$btnB.Width = 100
$btnB.Add_Click({ $lbl.Text = 'Done B'; $txt.Text = 'B' })

$form.Controls.AddRange(@($lbl, $txt, $chk, $btnA, $btnB))
$form.Show()

if ($NoActivate -or $prev -ne [IntPtr]::Zero) {
  # give focus back so the fixture is exercised strictly in the background
  [void][Win32Fg]::SetForegroundWindow($prev)
}

[void][System.Windows.Forms.Application]::Run($form)
