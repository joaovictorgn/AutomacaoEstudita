Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
codigo = shell.Run("cmd /c .\run.bat", 0, True)

' 0 = fechado normalmente; 3 = o app ja mostrou o motivo. ChrW evita problemas com acentos no arquivo.
If codigo = 9009 Then
    MsgBox "O Python n" & ChrW(227) & "o foi encontrado neste computador." & vbCrLf & vbCrLf & _
           "Instale o Python 3.13 (python.org/downloads), marcando a op" & ChrW(231) & ChrW(227) & "o Add python.exe to PATH, e tente de novo.", _
           vbCritical, "Automa" & ChrW(231) & ChrW(227) & "o Estudita"
ElseIf codigo <> 0 And codigo <> 3 Then
    MsgBox "O app fechou por causa de um erro. Abra de novo." & vbCrLf & vbCrLf & _
           "Se continuar acontecendo, envie o arquivo erros.log, da pasta:" & vbCrLf & _
           shell.ExpandEnvironmentStrings("%APPDATA%") & "\AutomacaoEstudita", _
           vbExclamation, "Automa" & ChrW(231) & ChrW(227) & "o Estudita"
End If
