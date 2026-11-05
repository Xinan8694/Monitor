' Launch the HDR OSD tray monitor without a console window.
Option Explicit
Dim sh, fso, here, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here
cmd = "pythonw.exe -B """ & here & "\app\hdrosd.py"""
sh.Run cmd, 0, False
