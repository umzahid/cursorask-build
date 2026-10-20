' Launch CursorAsk without a console window or an initial popup (startup shortcut).
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
shell.CurrentDirectory = fso.GetParentFolderName(WScript.ScriptFullName)
shell.Run "pythonw.exe ""cursor_ask.py"" --hidden --no-toast", 0, False
