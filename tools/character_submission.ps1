function Get-SubmissionInstruction($method, $name) {
    $matches = @($method.Body.Instructions | Where-Object {
        $_.Operand -is [Mono.Cecil.MemberReference] -and $_.Operand.Name -ceq $name
    })
    if ($matches.Count -ne 1) { throw "Unexpected $name in $($method.FullName)" }
    return $matches[0]
}

function Move-SubmissionInstructions($method, $first, $last, $before) {
    $il = $method.Body.GetILProcessor()
    $block = for ($instruction = $first; $instruction -ne $last.Next; $instruction = $instruction.Next) {
        $instruction
    }
    foreach ($instruction in @($method.Body.Instructions)) {
        if ($instruction.Operand -is [Mono.Cecil.Cil.Instruction] -and $instruction.Operand -eq $before) {
            $instruction.Operand = $first
        }
    }
    foreach ($instruction in $block) {
        $il.Remove($instruction)
        $il.InsertBefore($before, $instruction)
    }
}

function Add-CharacterSubmissionFix($module) {
    $backstory = $module.GetType('Failbetter.CharacterCreation.BackstorySelection')
    $firstSubmit = $backstory.Methods | Where-Object Name -ceq 'OnMainButtonClicked'
    $setActive = (Get-SubmissionInstruction $firstSubmit 'SetActive').Operand
    $unityObject = $module.GetTypeReferences() | Where-Object FullName -ceq 'UnityEngine.Object'
    $exists = [Mono.Cecil.MethodReference]::new('op_Implicit', $module.TypeSystem.Boolean, $unityObject)
    $exists.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($unityObject))
    $debugType = $module.GetTypeReferences() | Where-Object FullName -ceq 'UnityEngine.Debug'
    $warn = [Mono.Cecil.MethodReference]::new('LogWarning', $module.TypeSystem.Void, $debugType)
    $warn.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($module.TypeSystem.Object))

    $attributes = [Mono.Cecil.MethodAttributes]::Assembly -bor [Mono.Cecil.MethodAttributes]::Static
    $hide = [Mono.Cecil.MethodDefinition]::new('SetSubmissionObjectActiveIfPresent', $attributes, $module.TypeSystem.Void)
    $hide.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($setActive.DeclaringType))
    $hide.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($module.TypeSystem.Boolean))
    $backstory.Methods.Add($hide)
    $il = $hide.Body.GetILProcessor()
    $done = $il.Create([Mono.Cecil.Cil.OpCodes]::Ret)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_0)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Call, $exists)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Brfalse_S, $done)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_0)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_1)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Callvirt, $setActive)
    $il.Append($done)

    foreach ($case in @(
        @{ type = 'Failbetter.CharacterCreation.BackstorySelection'; method = 'OnMainButtonClicked'; latch = '_hasChosen'; target = '_currentBackstory'; setter = 'set_Backstory' },
        @{ type = 'Failbetter.CharacterCreation.CameoSelection'; method = 'OnSubmit'; latch = '_isSubmitting'; target = '_activeCameo'; setter = 'set_Cameo' },
        @{ type = 'Failbetter.NameAndTitleSelection'; method = 'Submit'; latch = '_isSubmitting'; target = '_titleSelector'; setter = 'set_Title' }
    )) {
        $type = $module.GetType($case.type)
        $method = $type.Methods | Where-Object Name -ceq $case.method
        $il = $method.Body.GetILProcessor()
        $lock = @($method.Body.Instructions | Where-Object {
            $_.OpCode.Code -eq 'Stfld' -and $_.Operand.Name -ceq $case.latch
        })
        if ($lock.Count -ne 1 -or $lock[0].Previous.OpCode.Code -ne 'Ldc_I4_1') { throw 'Unexpected submission latch' }
        $selection = Get-SubmissionInstruction $method $case.target
        $commit = Get-SubmissionInstruction $method $case.setter
        $start = $selection.Previous
        Move-SubmissionInstructions $method $start $commit $lock[0].Previous.Previous

        # Capture the actual selection before any UI objects are deactivated.
        $ready = $il.Create([Mono.Cecil.Cil.OpCodes]::Nop)
        foreach ($instruction in @($method.Body.Instructions)) {
            if ($instruction.Operand -is [Mono.Cecil.Cil.Instruction] -and $instruction.Operand -eq $start) {
                $instruction.Operand = $ready
            }
        }
        $il.InsertBefore($start, $ready)
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0))
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldfld, $selection.Operand))
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $exists))
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Brtrue_S, $start))
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldstr, "[MaskOfTheRose.ZH] $($case.type): selection is not ready."))
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $warn))
        $il.InsertBefore($start, $il.Create([Mono.Cecil.Cil.OpCodes]::Ret))

        $playerData = @($method.Body.Instructions | Where-Object { $_.Operand.Name -ceq 'get_PlayerCharacterData' })
        foreach ($read in $playerData) {
            foreach ($next in @($read, $read.Next)) {
                $il.InsertBefore($next, $il.Create([Mono.Cecil.Cil.OpCodes]::Dup))
                $il.InsertBefore($next, $il.Create([Mono.Cecil.Cil.OpCodes]::Brtrue_S, $next))
                $il.InsertBefore($next, $il.Create([Mono.Cecil.Cil.OpCodes]::Pop))
                $il.InsertBefore($next, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldstr, "[MaskOfTheRose.ZH] $($case.type): narrative state is not ready."))
                $il.InsertBefore($next, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $warn))
                $il.InsertBefore($next, $il.Create([Mono.Cecil.Cil.OpCodes]::Ret))
            }
        }
        $ui = Get-SubmissionInstruction $method 'SetActive'
        $ui.OpCode = [Mono.Cecil.Cil.OpCodes]::Call
        $ui.Operand = $hide
        $count = Get-SubmissionInstruction $method 'get_Count'
        $loopEnd = @($method.Body.Instructions | Where-Object OpCode -eq ([Mono.Cecil.Cil.OpCodes]::Bge_S))
        if ($loopEnd.Count -ne 1 -or $count.Previous.Operand.Name -cne '_submissionObjects') {
            throw 'Unexpected submission object loop'
        }
        $il.InsertBefore($count, $il.Create([Mono.Cecil.Cil.OpCodes]::Dup))
        $il.InsertBefore($count, $il.Create([Mono.Cecil.Cil.OpCodes]::Brtrue_S, $count))
        $il.InsertBefore($count, $il.Create([Mono.Cecil.Cil.OpCodes]::Pop))
        $il.InsertBefore($count, $il.Create([Mono.Cecil.Cil.OpCodes]::Br_S, $loopEnd[0].Next))
    }

    $summary = $module.GetType('Failbetter.CharacterCreation.CharacterCreationSummary')
    $method = $summary.Methods | Where-Object Name -ceq 'OnSectionClicked'
    $il = $method.Body.GetILProcessor()
    $hideBefore = Get-SubmissionInstruction $method 'HideSubmissionObjects'
    $lockStore = $hideBefore.Next.Next.Next
    $found = (Get-SubmissionInstruction $method 'TryGetValue').Next
    if ($lockStore.OpCode.Code -ne 'Stfld' -or $lockStore.Operand.Name -cne '_isSubmitting' -or $found.OpCode.Code -ne 'Brtrue_S') {
        throw 'Unexpected summary submission control flow'
    }
    $first = $hideBefore.Previous
    $check = $lockStore.Next
    foreach ($instruction in @($method.Body.Instructions)) {
        if ($instruction.Operand -is [Mono.Cecil.Cil.Instruction] -and $instruction.Operand -eq $first) {
            $instruction.Operand = $check
        }
    }
    Move-SubmissionInstructions $method $first $lockStore $found.Operand
    $enumName = Get-SubmissionInstruction $method 'GetName'
    $getSection = Get-SubmissionInstruction $method 'get_SummarySection'
    $il.InsertBefore($enumName, $il.Create([Mono.Cecil.Cil.OpCodes]::Callvirt, $getSection.Operand))
    $il.InsertBefore($enumName, $il.Create([Mono.Cecil.Cil.OpCodes]::Box, $getSection.Operand.ReturnType))
}

function Test-CharacterSubmissionFix($module) {
    foreach ($case in @(
        @{ type = 'Failbetter.CharacterCreation.BackstorySelection'; method = 'OnMainButtonClicked'; latch = '_hasChosen'; setter = 'set_Backstory' },
        @{ type = 'Failbetter.CharacterCreation.CameoSelection'; method = 'OnSubmit'; latch = '_isSubmitting'; setter = 'set_Cameo' },
        @{ type = 'Failbetter.NameAndTitleSelection'; method = 'Submit'; latch = '_isSubmitting'; setter = 'set_Title' }
    )) {
        $type = $module.GetType($case.type)
        $method = $type.Methods | Where-Object Name -ceq $case.method
        $commit = Get-SubmissionInstruction $method $case.setter
        $hide = Get-SubmissionInstruction $method 'SetSubmissionObjectActiveIfPresent'
        $latch = $commit.Next.Next.Next
        if ($latch.OpCode.Code -ne 'Stfld' -or $latch.Operand.Name -cne $case.latch -or $hide.Offset -le $latch.Offset) {
            throw "Submission order differs in $($case.type)"
        }
    }
    $summary = $module.GetType('Failbetter.CharacterCreation.CharacterCreationSummary')
    $method = $summary.Methods | Where-Object Name -ceq 'OnSectionClicked'
    $found = (Get-SubmissionInstruction $method 'TryGetValue').Next
    $hide = Get-SubmissionInstruction $method 'HideSubmissionObjects'
    $enumName = Get-SubmissionInstruction $method 'GetName'
    if ($found.Operand.Next -ne $hide -or $enumName.Previous.OpCode.Code -ne 'Box') {
        throw 'Summary can hide submission objects before resolving the choice'
    }
}
