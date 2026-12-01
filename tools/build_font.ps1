param(
    [Parameter(Mandatory)][string]$GameData,
    [Parameter(Mandatory)][string]$Output
)

$ErrorActionPreference = 'Stop'
$gameManaged = Join-Path (Resolve-Path -LiteralPath $GameData).Path 'Managed'
$outputManaged = Join-Path ([System.IO.Path]::GetFullPath($Output)) 'Managed'
New-Item -ItemType Directory -Force -Path $outputManaged | Out-Null
$companion = Join-Path $outputManaged 'MaskOfTheRose.Localization.dll'
$outTmp = Join-Path $outputManaged 'Unity.TextMeshPro.dll'
if ((Test-Path -LiteralPath $companion) -or (Test-Path -LiteralPath $outTmp)) {
    throw 'Use an output directory without an existing font patch.'
}
$source = Join-Path $PSScriptRoot 'ChineseFont.cs'
$compiler = Join-Path $env:windir 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$references = foreach ($name in @('Unity.TextMeshPro.dll', 'UnityEngine.CoreModule.dll',
        'UnityEngine.TextRenderingModule.dll', 'UnityEngine.TextCoreFontEngineModule.dll', 'netstandard.dll')) {
    '/reference:' + (Join-Path $gameManaged $name)
}
& $compiler /nologo /target:library /optimize+ "/out:$companion" @references $source
if ($LASTEXITCODE -ne 0) { throw 'Font companion compilation failed.' }

$cecil = Join-Path $PSScriptRoot '../../../Tools/XUnity.AutoTranslator/libs/MonoMod/Mono.Cecil.dll'
[void][System.Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $cecil).Path)
$tmp = [Mono.Cecil.ModuleDefinition]::ReadModule((Join-Path $gameManaged 'Unity.TextMeshPro.dll'))
$helper = [Mono.Cecil.ModuleDefinition]::ReadModule($companion)
try {
    $getter = $tmp.GetType('TMPro.TMP_Settings').Methods |
        Where-Object Name -EQ 'get_fallbackFontAssets'
    $hook = $helper.GetType('MaskOfTheRose.Localization.ChineseFont').Methods |
        Where-Object Name -EQ 'AddFallback'
    $returns = @($getter.Body.Instructions | Where-Object { $_.OpCode.Code -eq 'Ret' })
    if ($returns.Count -ne 1 -or $getter.Body.Instructions.Count -ne 3) {
        throw 'Unexpected TMP_Settings fallback getter for this build.'
    }
    $reference = $tmp.ImportReference($hook)
    $il = $getter.Body.GetILProcessor()
    $il.InsertBefore($returns[0], $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $reference))
    $tmp.Write($outTmp)
} finally {
    $helper.Dispose()
    $tmp.Dispose()
}
Get-FileHash -Algorithm SHA256 -LiteralPath $companion,$outTmp
