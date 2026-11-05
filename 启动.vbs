' Start hdrosd.py hidden in the system tray (no console window).
Option Explicit
Dim sh, fso, here, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here
cmd = "pythonw.exe """ & here & "\hdrosd.py"""
sh.Run cmd, 0, False
