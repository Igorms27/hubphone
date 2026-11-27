Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
currentDir = fso.GetParentFolderName(WScript.ScriptFullName)
ps1Path = currentDir & "\scripts\GalaxyHub.ps1"
cmd = "powershell.exe -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & ps1Path & """"
sh.CurrentDirectory = currentDir
sh.Run cmd, 0, False
