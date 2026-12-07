$relationshipLabels = [ordered]@{
    'friend' = '朋友'
    'friendship' = '友谊'
    'encounters without romance' = '没有浪漫情愫的邂逅'
    'chaste romance' = '柏拉图式恋情'
    'passionate romance' = '热烈的恋情'
}

function Get-RelationshipDisplaySetter($method) {
    $setters = @($method.Body.Instructions | Where-Object {
        $_.Operand -is [Mono.Cecil.MethodReference] -and $_.Operand.FullName -match 'TMPro\..*::set_text\(System.String\)$'
    })
    if ($setters.Count -ne 1) { throw 'Expected one relationship-label text setter' }
    return $setters[0]
}

function Add-RelationshipDisplayTranslation($module) {
    $type = $module.GetType('Failbetter.CharacterCreation.SummaryHeartsDesire')
    $enable = $type.Methods | Where-Object Name -ceq 'OnEnable'
    $setter = Get-RelationshipDisplaySetter $enable
    if ($setter.Previous.Operand.Name -cne 'ToTitleCase') { throw 'Unexpected relationship-label formatting' }

    $attributes = [Mono.Cecil.MethodAttributes]::Private -bor [Mono.Cecil.MethodAttributes]::Static
    $translate = [Mono.Cecil.MethodDefinition]::new('TranslateRelationshipLabel', $attributes, $module.TypeSystem.String)
    $translate.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($module.TypeSystem.String))
    $type.Methods.Add($translate)
    $equals = [Mono.Cecil.MethodReference]::new('op_Equality', $module.TypeSystem.Boolean, $module.TypeSystem.String)
    for ($argument = 0; $argument -lt 2; $argument++) {
        $equals.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($module.TypeSystem.String))
    }

    $il = $translate.Body.GetILProcessor()
    foreach ($row in $relationshipLabels.GetEnumerator()) {
        $next = $il.Create([Mono.Cecil.Cil.OpCodes]::Nop)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_0)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldstr, $row.Key)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Call, $equals)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Brfalse_S, $next)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldstr, $row.Value)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ret)
        $il.Append($next)
    }
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_0)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ret)

    # Translate the display copy before title-casing, leaving the Ink/save value unchanged.
    $display = $enable.Body.GetILProcessor()
    $capitalize = $setter.Previous.Previous
    if ($capitalize.OpCode.Code -ne 'Ldc_I4_0') { throw 'Unexpected title-case argument' }
    $display.InsertBefore($capitalize, $display.Create([Mono.Cecil.Cil.OpCodes]::Call, $translate))
}

function Test-RelationshipDisplayTranslation($module) {
    $type = $module.GetType('Failbetter.CharacterCreation.SummaryHeartsDesire')
    $translate = $type.Methods | Where-Object Name -ceq 'TranslateRelationshipLabel'
    $enable = $type.Methods | Where-Object Name -ceq 'OnEnable'
    $setter = Get-RelationshipDisplaySetter $enable
    $call = $setter.Previous.Previous.Previous
    if ($call.OpCode.Code -ne 'Call' -or $call.Operand.FullName -cne $translate.FullName) {
        throw 'Missing relationship display hook'
    }
    $strings = @($translate.Body.Instructions | Where-Object OpCode -eq ([Mono.Cecil.Cil.OpCodes]::Ldstr) |
        ForEach-Object Operand)
    $expected = @($relationshipLabels.GetEnumerator() | ForEach-Object { $_.Key; $_.Value })
    if ($strings.Count -ne $expected.Count) { throw 'Relationship display mapping size differs' }
    for ($i = 0; $i -lt $expected.Count; $i++) {
        if ($strings[$i] -cne $expected[$i]) { throw 'Relationship display mapping differs' }
    }
}
