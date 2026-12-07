param(
    [Parameter(Mandatory)][string]$GameData,
    [string]$Changes,
    [string]$Output
)

$ErrorActionPreference = 'Stop'
$lib = Join-Path $PSScriptRoot '../../../Tools/XUnity.AutoTranslator/libs/MonoMod/Mono.Cecil.dll'
[void][System.Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $lib).Path)
$managed = Join-Path (Resolve-Path -LiteralPath $GameData).Path 'Managed'
if ($Changes) {
    . (Join-Path $PSScriptRoot 'relationship_display.ps1')
    . (Join-Path $PSScriptRoot 'character_submission.ps1')
    if (-not $Output) { throw 'A target directory is required.' }
    $outputManaged = Join-Path $Output 'Managed'
    New-Item -ItemType Directory -Force -Path $outputManaged | Out-Null
    $plan = Get-Content -Raw -Encoding utf8 -LiteralPath $Changes | ConvertFrom-Json
    foreach ($group in ($plan | Group-Object assembly)) {
        $assembly = $group.Name
        if ([System.IO.Path]::GetFileName($assembly) -ne $assembly -or
            $assembly -notmatch '^(?:Assembly-CSharp|Failbetter\.[A-Za-z.]+)\.dll$') {
            throw "Invalid local managed assembly: $assembly"
        }
        $target = Join-Path $outputManaged $assembly
        if (Test-Path -LiteralPath $target) { throw "Build target already exists: $target" }
        $module = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $managed $assembly))
        try {
            foreach ($row in $group.Group) {
                $method = $module.LookupToken([int]$row.token)
                if (-not $method.HasBody -or $method.FullName -cne $row.method) {
                    throw "Method differs from source: $($row.method)"
                }
                $instruction = $method.Body.Instructions[[int]$row.index]
                if ($instruction.OpCode.Code -ne 'Ldstr' -or $instruction.Operand -cne $row.source) {
                    throw "Source string differs at $($row.method), index $($row.index)"
                }
                $instruction.Operand = [string]$row.translation
            }
            if ($assembly -ceq 'Assembly-CSharp.dll') {
                Add-RelationshipDisplayTranslation $module
                Add-CharacterSubmissionFix $module
            }
            $module.Write($target)
        } finally {
            $module.Dispose()
        }
    }
    return
}

$displayLiterals = @{
    'Failbetter.AutoPlayToggle::SetLabelFromPreference' = @('On','Off')
    'Failbetter.GameSlot::InitializeAsFull' = @('Slot {0}')
    'Failbetter.BuildNumberDisplayer::Start' = @('Build: ')
    'Failbetter.RestoreBackupSaveConfirmation::OnBackupSaveLoaded' = @(
        'Are you sure you want to restore the backup save?', "`nThis will replace the save in slot {0}."
    )
    'Failbetter.Codex.CodexStatusTabPanel::SetCensusPageTexts' = @('census page','census pages')
    'Failbetter.Codex.CodexStatusTabPanel::SetPenniesTexts' = @('penny','pennies')
}
$rows = foreach ($file in (Get-ChildItem -LiteralPath $managed -File | Where-Object Name -Match '^(Assembly-CSharp|Failbetter\..+)\.dll$')) {
    $module = [Mono.Cecil.ModuleDefinition]::ReadModule($file.FullName)
    try {
        foreach ($type in $module.GetTypes()) {
            foreach ($method in $type.Methods) {
                if (-not $method.HasBody) { continue }
                $known = $displayLiterals[$type.FullName + '::' + $method.Name]
                $instructions = $method.Body.Instructions
                for ($i = 0; $i -lt $instructions.Count - 1; $i++) {
                    $instruction = $instructions[$i]
                    if ($instruction.OpCode.Code -ne 'Ldstr' -or $instruction.Operand -notmatch '[A-Za-z]{2}') { continue }
                    $next = $instructions[$i + 1]
                    $setter = $next.Operand -is [Mono.Cecil.MethodReference] -and
                        $next.Operand.FullName -match '(TMPro\.(?:TMP_Text|TextMeshProUGUI)|UnityEngine\.UI\.Text)::set_text\('
                    if (-not $setter -and $instruction.Operand -cnotin $known) {
                        continue
                    }
                    if ($type.Namespace -match '^TMPro\.' -or $type.FullName -match '\.(Debug|Testing)') { continue }
                    [PSCustomObject]@{
                        assembly = $file.Name
                        token = $method.MetadataToken.ToInt32()
                        method = $method.FullName
                        index = $i
                        source = $instruction.Operand
                    }
                }
            }
        }
    } finally {
        $module.Dispose()
    }
}
ConvertTo-Json -InputObject @($rows) -Depth 4
