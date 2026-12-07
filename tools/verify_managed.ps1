param(
    [Parameter(Mandatory)][string]$Payload,
    [Parameter(Mandatory)][string]$Expected
)

$ErrorActionPreference = 'Stop'
$cecil = Join-Path $PSScriptRoot '../../../Tools/XUnity.AutoTranslator/libs/MonoMod/Mono.Cecil.dll'
[void][System.Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $cecil).Path)
. (Join-Path $PSScriptRoot 'relationship_display.ps1')
. (Join-Path $PSScriptRoot 'character_submission.ps1')
$managed = Join-Path (Resolve-Path -LiteralPath $Payload).Path 'Managed'
$rows = Get-Content -LiteralPath $Expected -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($group in ($rows | Group-Object assembly)) {
    $module = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $managed $group.Name))
    try {
        $methods = [System.Collections.Generic.Dictionary[string,Mono.Cecil.MethodDefinition]]::new([StringComparer]::Ordinal)
        $wanted = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        foreach ($row in $group.Group) { [void]$wanted.Add($row.method) }
        foreach ($type in $module.GetTypes()) {
            foreach ($candidate in $type.Methods) {
                if ($wanted.Contains($candidate.FullName)) {
                    $methods.Add($candidate.FullName, $candidate)
                }
            }
        }
        foreach ($row in $group.Group) {
            $method = $methods[$row.method]
            if (-not $method.HasBody) {
                throw "Missing mapped managed method: $($row.method)"
            }
            $instruction = $method.Body.Instructions[[int]$row.index]
            if ($instruction.OpCode.Code -ne 'Ldstr' -or $instruction.Operand -cne $row.translation) {
                throw "Localized managed string differs in $($row.method), index $($row.index)"
            }
        }
        if ($group.Name -ceq 'Assembly-CSharp.dll') {
            Test-RelationshipDisplayTranslation $module
            Test-CharacterSubmissionFix $module
        }
    } finally {
        $module.Dispose()
    }
}
$tmp = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $managed 'Unity.TextMeshPro.dll'))
$font = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $managed 'MaskOfTheRose.Localization.dll'))
try {
    $getter = $tmp.GetType('TMPro.TMP_Settings').Methods | Where-Object Name -EQ 'get_fallbackFontAssets'
    $hook = $font.GetType('MaskOfTheRose.Localization.ChineseFont').Methods | Where-Object Name -EQ 'AddFallback'
    $calls = @($getter.Body.Instructions | Where-Object {
        $_.OpCode.Code -eq 'Call' -and $_.Operand.FullName -ceq $hook.FullName
    })
    if ($calls.Count -ne 1 -or $calls[0].Next.OpCode.Code -ne 'Ret' -or
        $calls[0].Operand.DeclaringType.Scope.Name -cne $font.Assembly.Name.Name) {
        throw 'Expected exactly one TMP fallback call to the included companion, immediately before return.'
    }
} finally {
    $tmp.Dispose()
    $font.Dispose()
}
& (Join-Path $PSScriptRoot 'attic_state_guards.ps1') -Source (Join-Path $managed 'Failbetter.AtticHub.dll') -Verify
[pscustomobject]@{ managed_ui = $rows.Count; tmp_fallback_hook = $true; relationship_display = $true; character_submission = $true; attic_state_guards = $true } | ConvertTo-Json -Compress
