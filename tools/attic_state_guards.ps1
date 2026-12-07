param(
    [Parameter(Mandatory)][string]$Source,
    [string]$Output,
    [switch]$Verify
)

$ErrorActionPreference = 'Stop'
if (-not ('Mono.Cecil.ModuleDefinition' -as [type])) {
    $cecil = Join-Path $PSScriptRoot '../../../Tools/XUnity.AutoTranslator/libs/MonoMod/Mono.Cecil.dll'
    [void][Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $cecil).Path)
}

# Each callback accepts only the source states registered by its panel.
$panels = [ordered]@{
    'Failbetter.AtticHub.AtticHubWardrobe' = [ordered]@{
        Show = @('Top')
        OnDetailViewRequested = @('Summary')
        OnGoBackFromSummaryRequested = @('Summary')
        OnGoBackFromDetailViewRequested = @('Face', 'Hat', 'Lapel', 'Torso')
    }
    'Failbetter.AtticHub.Map.AtticHubMap' = [ordered]@{
        OnGoBackFromDetailViewRequested = @('Details')
        OnGoBackFromListViewRequested = @('List')
        OnListItemClicked = @('List')
    }
    'Failbetter.AtticHub.AtticHub' = [ordered]@{
        OnIntroModalConfirmed = @('IntroModal')
        OnExitMapRequested = @('Map')
        OnExitStorycraftingSelectionRequested = @('StorycraftingSelection')
        OnExitWardrobeRequested = @('Wardrobe')
        OnHubStateChangeRequestedByMainMenu = @('MainMenu')
    }
}

$module = [Mono.Cecil.ModuleDefinition]::ReadModule((Resolve-Path -LiteralPath $Source).Path)
try {
    $wardrobe = $module.GetType('Failbetter.AtticHub.AtticHubWardrobe')
    $detail = $wardrobe.Methods | Where-Object Name -ceq 'OnDetailViewRequested'
    $getters = @($detail.Body.Instructions | Where-Object { $_.Operand.Name -ceq 'get_CurrentState' })
    $expected = if ($Verify) { 2 } else { 1 }
    if ($getters.Count -ne $expected) { throw 'Unexpected wardrobe state getter count' }
    $originalGetter = $getters[-1].Operand

    foreach ($panel in $panels.GetEnumerator()) {
        $type = $module.GetType($panel.Key)
        $stateField = $type.Fields | Where-Object Name -ceq '_stateMachine'
        $enum = $stateField.FieldType.GenericArguments[0].Resolve()
        $getter = [Mono.Cecil.MethodReference]::new(
            $originalGetter.Name, $originalGetter.ReturnType, $stateField.FieldType)
        $getter.HasThis = $true

        foreach ($entry in $panel.Value.GetEnumerator()) {
            $label = "$($type.Name).$($entry.Key)"
            $method = $type.Methods | Where-Object Name -ceq $entry.Key
            $instructions = $method.Body.Instructions
            $moves = @($instructions | Where-Object {
                $_.Operand.Name -ceq 'MoveNext' -and $_.Operand.DeclaringType.FullName -ceq $stateField.FieldType.FullName
            })
            if ($moves.Count -ne 1) { throw "Unexpected state transition in $label" }
            $states = @($entry.Value | ForEach-Object {
                $name = $_
                $state = $enum.Fields | Where-Object Name -ceq $name
                if (-not $state.HasConstant) { throw "Unknown state $name in $label" }
                $state.Constant
            })

            if ($Verify) {
                $returnOffset = $states.Count * 5
                for ($i = 0; $i -lt $states.Count; $i++) {
                    $offset = $i * 5
                    if ($instructions[$offset].OpCode.Code -ne 'Ldarg_0' -or
                        $instructions[$offset + 1].OpCode.Code -ne 'Ldfld' -or
                        $instructions[$offset + 1].Operand.FullName -cne $stateField.FullName -or
                        $instructions[$offset + 2].OpCode.Code -ne 'Callvirt' -or
                        $instructions[$offset + 2].Operand.FullName -cne $getter.FullName -or
                        $instructions[$offset + 3].OpCode.Code -ne 'Ldc_I4' -or
                        $instructions[$offset + 3].Operand -ne $states[$i] -or
                        $instructions[$offset + 4].OpCode.Code -ne 'Beq_S' -or
                        $instructions[$offset + 4].Operand -ne $instructions[$returnOffset + 1]) {
                        throw "Missing state guard in $label"
                    }
                }
                if ($instructions[$returnOffset].OpCode.Code -ne 'Ret') {
                    throw "Missing early return in $label"
                }
                continue
            }

            $il = $method.Body.GetILProcessor()
            $original = $instructions[0]
            foreach ($state in $states) {
                $il.InsertBefore($original, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0))
                $il.InsertBefore($original, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldfld, $stateField))
                $il.InsertBefore($original, $il.Create([Mono.Cecil.Cil.OpCodes]::Callvirt, $getter))
                $il.InsertBefore($original, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldc_I4, [int]$state))
                $il.InsertBefore($original, $il.Create([Mono.Cecil.Cil.OpCodes]::Beq_S, $original))
            }
            $il.InsertBefore($original, $il.Create([Mono.Cecil.Cil.OpCodes]::Ret))
        }
    }

    if (-not $Verify) { $module.Write($Output) }
} finally {
    $module.Dispose()
}
