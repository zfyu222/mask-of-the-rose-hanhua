    function StageReleasePayload {
        $script:deltaStage = Within $stateDir ('delta-' + [Guid]::NewGuid().ToString('N'))
        $decoder = Within $PSScriptRoot 'xdelta3.exe'
        if ((Digest $decoder) -ne $config.decoder_sha256) { throw '补丁工具不完整，请重新解压。' }
        $null = New-Item -ItemType Directory -Path $deltaStage
        $materialized = @{}
        foreach ($file in $manifest.files) {
            $patch = Within $root $file.archive_path
            if ((Digest $patch) -ne $file.archive_sha256) { throw '补丁文件不完整，请重新解压。' }
            $target = Within $root $file.path
            $current = Digest $target
            if ($current -eq $file.sha256) { continue }
            if (!$file.source_sha256) {
                if ($file.sha256 -ne $file.archive_sha256) { throw '载荷校验失败。' }
                $materialized[$file.path] = $patch
                continue
            }
            $saved = Within $stateDir ('original/' + $file.path)
            if ($current -eq $file.source_sha256) { $source = $target }
            elseif ((Digest $saved) -eq $file.source_sha256) { $source = $saved }
            else { throw ('游戏资源版本不匹配：' + $file.path) }
            $slot = Within $deltaStage ([string]$materialized.Count)
            $null = New-Item -ItemType Directory -Path $slot
            Copy-Item -LiteralPath $source -Destination (Within $slot 'source.bin')
            Copy-Item -LiteralPath $patch -Destination (Within $slot 'patch.bin')
            $oldOptions = $env:XDELTA
            Push-Location -LiteralPath $slot
            try {
                $env:XDELTA = $null
                & $decoder -q -d -s source.bin patch.bin result.bin
                if ($LASTEXITCODE -ne 0) { throw ('游戏资源重建失败：' + $file.path) }
            } finally {
                Pop-Location
                $env:XDELTA = $oldOptions
            }
            $result = Within $slot 'result.bin'
            if ((Digest $result) -ne $file.sha256) { throw ('重建校验失败：' + $file.path) }
            $materialized[$file.path] = $result
        }
        return $materialized
    }
    function RemoveReleaseStage {
        if (!$deltaStage -or ![IO.Directory]::Exists($deltaStage)) { return }
        foreach ($directory in [IO.Directory]::GetDirectories($deltaStage)) {
            $slot = Within $deltaStage ([IO.Path]::GetFileName($directory))
            foreach ($name in @('source.bin','patch.bin','result.bin')) {
                [IO.File]::Delete((Within $slot $name))
            }
            [IO.Directory]::Delete($slot)
        }
        [IO.Directory]::Delete($deltaStage)
    }
