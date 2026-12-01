# Install agents, skills, the harness prompt and seed files into a pi or
# Claude Code target. Copy mode only.
#
# Usage: powershell -ExecutionPolicy Bypass -File scripts\install.ps1
#          [--harness pi|claude] [--target DIR] [--lang en|es]
#          [--copy] [--dry-run] [--uninstall] [-h|--help]

$ErrorActionPreference = 'Stop'

function Write-Out([string]$Text) {
    [Console]::Out.Write($Text + "`n")
}

function Stop-Install([string]$Message) {
    [Console]::Error.Write("install: error: $Message`n")
    exit 2
}

function Show-Usage {
    Write-Out @'
usage: install.ps1 [--harness pi|claude] [--target DIR] [--lang en|es]
                   [--copy] [--dry-run] [--uninstall] [-h|--help]

  --harness H   pi (default) or claude
  --target DIR  harness directory; default per harness
  --lang L      en (default) or es
  --copy        accepted and ignored: this installer always copies
  --dry-run     print the actions and write nothing
  --uninstall   remove what a previous run installed
  -h, --help    print this help
'@.Replace("`r`n", "`n")
}

$harness = 'pi'
$lang = 'en'
$target = ''
$dryRun = $false
$uninstall = $false

$i = 0
while ($i -lt $args.Count) {
    $flag = [string]$args[$i]
    switch -CaseSensitive ($flag) {
        { $_ -ceq '-h' -or $_ -ceq '--help' } { Show-Usage; exit 0 }
        '--copy' { $i += 1 }
        '--dry-run' { $dryRun = $true; $i += 1 }
        '--uninstall' { $uninstall = $true; $i += 1 }
        { $_ -ceq '--harness' -or $_ -ceq '--lang' -or $_ -ceq '--target' } {
            if ($i + 1 -ge $args.Count) { Stop-Install "$flag needs a value" }
            $value = [string]$args[$i + 1]
            if ($flag -ceq '--target' -and $value -eq '') { Stop-Install '--target needs a non-empty value' }
            if ($flag -ceq '--harness') { $harness = $value }
            elseif ($flag -ceq '--lang') { $lang = $value }
            else { $target = $value }
            $i += 2
        }
        default { Stop-Install "unknown argument: $flag" }
    }
}

if ($harness -cne 'pi' -and $harness -cne 'claude') {
    Stop-Install "invalid --harness value: $harness (expected pi or claude)"
}
if ($lang -cne 'en' -and $lang -cne 'es') {
    Stop-Install "invalid --lang value: $lang (expected en or es)"
}

try {
    if ($harness -ceq 'pi') {
        $promptDest = 'AGENTS.md'
        $seedFiles = @('settings.json', 'mcp.json')
        $envTarget = $env:PI_CODING_AGENT_DIR
        $homeSubdirectory = @('.pi', 'agent')
    }
    else {
        $promptDest = 'CLAUDE.md'
        $seedFiles = @()
        $envTarget = $env:CLAUDE_CONFIG_DIR
        $homeSubdirectory = @('.claude')
    }

    if ($target -eq '') { $target = $envTarget }
    if (-not $target) {
        if (-not $HOME) { Stop-Install 'HOME is not set; pass --target DIR' }
        $target = [System.IO.Path]::Combine([string[]](@($HOME) + $homeSubdirectory))
    }
    if (-not [System.IO.Path]::IsPathRooted($target)) {
        $target = [System.IO.Path]::Combine((Get-Location).ProviderPath, $target)
    }

    if ([System.IO.File]::Exists($target)) {
        Stop-Install "target is not a directory: $target"
    }

    $root = [System.IO.Path]::GetDirectoryName($PSScriptRoot)
    $manifestPath = [System.IO.Path]::Combine($target, '.agentic-toolkit.manifest')
}
catch {
    Stop-Install $_.Exception.Message
}
$manifestHeader = '# agentic-toolkit manifest v1'
$separator = [System.IO.Path]::DirectorySeparatorChar
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Get-DiskPath([string]$Dest) {
    [System.IO.Path]::Combine($target, $Dest.Replace('/', $separator))
}

function Test-Present([string]$Path) {
    [bool](Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue)
}

function Get-Sha256([string]$Path) {
    $stream = [System.IO.File]::OpenRead($Path)
    try {
        $hasher = [System.Security.Cryptography.SHA256]::Create()
        try { $hash = $hasher.ComputeHash($stream) }
        finally { $hasher.Dispose() }
    }
    finally { $stream.Dispose() }
    [System.BitConverter]::ToString($hash).Replace('-', '').ToLowerInvariant()
}

function New-OrdinalTable {
    New-Object System.Collections.Hashtable ([System.StringComparer]::Ordinal)
}

function Remove-File([string]$Path) {
    if (-not [System.IO.File]::Exists($Path)) { return }
    [System.IO.File]::SetAttributes($Path, [System.IO.FileAttributes]::Normal)
    [System.IO.File]::Delete($Path)
}

function Get-RealChildren([System.IO.DirectoryInfo]$Directory) {
    $Directory.GetFileSystemInfos() |
        Where-Object { -not ($_.Attributes -band [System.IO.FileAttributes]::ReparsePoint) }
}

function Test-RealDirectory($Item) {
    $Item.PSIsContainer -and -not ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
}

function Test-AncestorsAreRealDirectories([string]$Dest) {
    $ancestor = $Dest
    while ($ancestor.Contains('/')) {
        $ancestor = $ancestor.Substring(0, $ancestor.LastIndexOf('/'))
        $disk = Get-Item -LiteralPath (Get-DiskPath $ancestor) -Force -ErrorAction SilentlyContinue
        $recorded = $script:records[$ancestor]
        if ($disk -and $recorded -and $recorded[0] -ceq 'dir' -and -not (Test-RealDirectory $disk)) { return $false }
    }
    $true
}

function Add-Plan([string]$Kind, [string]$Dest, [string]$Source) {
    if ($Dest.Contains("`t") -or $Dest.Contains("`n") -or $Source.Contains("`t") -or $Source.Contains("`n")) {
        Stop-Install "path contains a tab or newline: $Dest"
    }
    $script:plan.Add([pscustomobject]@{ Kind = $Kind; Dest = $Dest; Source = $Source })
}

function Add-CopyTree([string]$SourceDir, [string]$Dest) {
    Add-Plan 'root' $Dest '-'
    Add-CopyChildren (Get-Item -LiteralPath $SourceDir) $Dest
}

function Add-CopyChildren([System.IO.DirectoryInfo]$Directory, [string]$Dest) {
    foreach ($child in Get-RealChildren $Directory) {
        $childDest = "$Dest/$($child.Name)"
        if ($child -is [System.IO.DirectoryInfo]) {
            Add-Plan 'dir' $childDest '-'
            Add-CopyChildren $child $childDest
        }
        else {
            Add-Plan 'file' $childDest $child.FullName
        }
    }
}

function Add-Artifacts([string]$Container, [string]$Marker) {
    Add-Plan 'dir' $Container '-'
    $containerDir = [System.IO.Path]::Combine($root, $Container)
    if (-not [System.IO.Directory]::Exists($containerDir)) { return }
    foreach ($category in Get-RealChildren (Get-Item -LiteralPath $containerDir)) {
        if ($category -isnot [System.IO.DirectoryInfo] -or $category.Name.StartsWith('.', [System.StringComparison]::Ordinal)) { continue }
        foreach ($artifact in Get-RealChildren $category) {
            if ($artifact -isnot [System.IO.DirectoryInfo] -or $artifact.Name.StartsWith('.', [System.StringComparison]::Ordinal)) { continue }
            if (-not [System.IO.File]::Exists([System.IO.Path]::Combine($artifact.FullName, $Marker))) { continue }
            Add-CopyTree $artifact.FullName "$Container/$($artifact.Name)"
        }
    }
}

function Build-Plan {
    $script:plan = New-Object 'System.Collections.Generic.List[object]'
    if ($lang -ceq 'es') { $promptName = 'PROMPT.es.md' } else { $promptName = 'PROMPT.md' }
    Add-Plan 'file' $promptDest ([System.IO.Path]::Combine($root, 'harness', $promptName))
    foreach ($seedFile in $seedFiles) {
        $exampleName = $seedFile.Replace('.json', '.example.json')
        Add-Plan 'seed' $seedFile ([System.IO.Path]::Combine($root, 'harness', $exampleName))
    }
    Add-Artifacts 'agents' 'AGENT.md'
    Add-Artifacts 'skills' 'SKILL.md'
    $script:plan.Sort([System.Comparison[object]] { param($a, $b) [string]::CompareOrdinal($a.Dest, $b.Dest) })
}

function Invoke-Write([scriptblock]$Change) {
    if (-not $script:dryRun) { & $Change }
}

function Invoke-Act($Item) {
    $path = Get-DiskPath $Item.Dest
    switch ($Item.Kind) {
        { $_ -ceq 'dir' -or $_ -ceq 'root' } { [void][System.IO.Directory]::CreateDirectory($path) }
        default { [System.IO.File]::Copy($Item.Source, $path) }
    }
}

function Add-Record($Item) {
    switch ($Item.Kind) {
        { $_ -ceq 'dir' -or $_ -ceq 'root' } { $entry = @('dir', $Item.Dest, '-') }
        default { $entry = @('file', $Item.Dest, (Get-Sha256 (Get-DiskPath $Item.Dest))) }
    }
    $prefix = "$($Item.Dest)/"
    foreach ($stale in @($script:records.Keys | Where-Object { $_.StartsWith($prefix, [System.StringComparison]::Ordinal) })) {
        $script:records.Remove($stale)
    }
    $script:records[$Item.Dest] = $entry
}

function Write-Manifest {
    if ($script:records.Count -eq 0) { return }
    $dests = New-Object 'System.Collections.Generic.List[string]'
    $dests.AddRange([string[]]$script:records.Keys)
    $dests.Sort([System.StringComparer]::Ordinal)
    $text = New-Object System.Text.StringBuilder
    [void]$text.Append($manifestHeader).Append("`n")
    foreach ($dest in $dests) {
        $entry = $script:records[$dest]
        [void]$text.Append($entry[0]).Append("`t").Append($entry[1]).Append("`t").Append($entry[2]).Append("`n")
    }
    $temp = "$manifestPath.$PID"
    $backup = "$manifestPath.old.$PID"
    try {
        [System.IO.File]::WriteAllText($temp, $text.ToString(), $utf8NoBom)
        if ([System.IO.File]::Exists($manifestPath)) {
            [System.IO.File]::Replace($temp, $manifestPath, $backup)
            [System.IO.File]::Delete($backup)
        }
        else {
            [System.IO.File]::Move($temp, $manifestPath)
        }
    }
    catch {
        if (-not [System.IO.File]::Exists($manifestPath) -and [System.IO.File]::Exists($backup)) {
            [System.IO.File]::Move($backup, $manifestPath)
        }
        throw
    }
    finally {
        if ([System.IO.File]::Exists($temp)) { [System.IO.File]::Delete($temp) }
    }
}

function Read-Manifest {
    $loaded = New-OrdinalTable
    $item = Get-Item -LiteralPath $manifestPath -Force -ErrorAction SilentlyContinue
    if (-not $item) { return $loaded }
    $malformed = "unreadable or malformed manifest: $manifestPath"
    if ($item.PSIsContainer -or ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
        Stop-Install $malformed
    }
    $lines = New-Object 'System.Collections.Generic.List[string]'
    $lines.AddRange([string[]]($utf8NoBom.GetString([System.IO.File]::ReadAllBytes($manifestPath)).Split("`n")))
    if ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -eq '') { $lines.RemoveAt($lines.Count - 1) }
    if ($lines.Count -eq 0 -or -not [string]::Equals($lines[0], $manifestHeader, [System.StringComparison]::Ordinal)) { Stop-Install $malformed }
    foreach ($line in $lines.GetRange(1, $lines.Count - 1)) {
        $field = $line.Split("`t")
        if ($field.Count -ne 3 -or $field[1] -eq '' -or $field[2] -eq '') { Stop-Install $malformed }
        if ($field[0] -cne 'dir' -and $field[0] -cne 'link' -and $field[0] -cne 'file') { Stop-Install $malformed }
        if ($field[0] -ceq 'dir' -and $field[2] -cne '-') { Stop-Install $malformed }
        if ([System.IO.Path]::IsPathRooted($field[1]) -or ($field[1].Replace('\', '/').Split('/') -contains '..')) {
            Stop-Install $malformed
        }
        if ($loaded.ContainsKey($field[1])) { Stop-Install $malformed }
        if ($field[0] -ceq 'link') {
            Stop-Install "manifest holds link records, which this installer never follows: $manifestPath"
        }
        $loaded[$field[1]] = $field
    }
    $loaded
}

function Get-Outcome($Item) {
    if (-not (Test-AncestorsAreRealDirectories $Item.Dest)) { return 'skip (modified since install)' }
    $disk = Get-Item -LiteralPath (Get-DiskPath $Item.Dest) -Force -ErrorAction SilentlyContinue
    if (-not $disk) { return 'create' }
    $isDirectory = $Item.Kind -ceq 'dir' -or $Item.Kind -ceq 'root'
    if ($isDirectory) { $want = @('dir', $Item.Dest, '-') }
    elseif ($disk.PSIsContainer) { $want = @('file', $Item.Dest, '') }
    else { $want = @('file', $Item.Dest, (Get-Sha256 $disk.FullName)) }
    $recorded = $script:records[$Item.Dest]
    if ($recorded -and $recorded[0] -cne $want[0]) {
        return 'skip (installed in another mode; run --uninstall first)'
    }
    if ($recorded -and $isDirectory -and -not (Test-RealDirectory $disk)) { return 'skip (modified since install)' }
    if ($recorded -and $recorded[2] -ceq $want[2]) {
        if ($Item.Kind -ceq 'file' -and (Get-Sha256 $Item.Source) -cne $want[2]) { return 'update' }
        return 'unchanged'
    }
    if ($Item.Kind -ceq 'seed') { return 'present' }
    if ($Item.Kind -ceq 'dir' -and $disk.PSIsContainer) { return 'present' }
    $isRegularFile = -not $disk.PSIsContainer -and -not ($disk.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
    if ($Item.Kind -ceq 'file' -and -not $recorded -and $isRegularFile -and (Get-Sha256 $Item.Source) -ceq $want[2]) {
        return 'present (not managed)'
    }
    if ($recorded) { return 'skip (modified since install)' }
    'skip (not installed by this installer)'
}

function Test-InsideSkippedDirectory([string]$Dest, $SkippedDirectories) {
    $ancestor = $Dest
    while ($ancestor.Contains('/')) {
        $ancestor = $ancestor.Substring(0, $ancestor.LastIndexOf('/'))
        if ($SkippedDirectories.Contains($ancestor)) { return $true }
    }
    $false
}

function Assert-ReadableDirectory([string]$Path) {
    try { [void][System.IO.Directory]::GetFileSystemEntries($Path) }
    catch { Stop-Install "unreadable source directory: $Path" }
}

function Assert-ReadableFile([string]$Path) {
    try { [System.IO.File]::OpenRead($Path).Dispose() }
    catch { Stop-Install "unreadable source file: $Path" }
}

function Assert-ReadableTree([string]$Path) {
    Assert-ReadableDirectory $Path
    foreach ($child in Get-RealChildren (Get-Item -LiteralPath $Path)) {
        if ($child -is [System.IO.DirectoryInfo]) { Assert-ReadableTree $child.FullName }
        else { Assert-ReadableFile $child.FullName }
    }
}

function Assert-ReadableSources {
    if ($lang -ceq 'es') { $promptName = 'PROMPT.es.md' } else { $promptName = 'PROMPT.md' }
    Assert-ReadableFile ([System.IO.Path]::Combine($root, 'harness', $promptName))
    foreach ($seedFile in $seedFiles) {
        Assert-ReadableFile ([System.IO.Path]::Combine($root, 'harness', $seedFile.Replace('.json', '.example.json')))
    }
    foreach ($container in @('agents', 'skills')) {
        $containerDir = [System.IO.Path]::Combine($root, $container)
        if (-not [System.IO.Directory]::Exists($containerDir)) { continue }
        if ($container -ceq 'skills') { $marker = 'SKILL.md' } else { $marker = 'AGENT.md' }
        Assert-ReadableDirectory $containerDir
        foreach ($category in Get-RealChildren (Get-Item -LiteralPath $containerDir)) {
            if ($category -isnot [System.IO.DirectoryInfo] -or $category.Name.StartsWith('.', [System.StringComparison]::Ordinal)) { continue }
            Assert-ReadableDirectory $category.FullName
            foreach ($artifact in Get-RealChildren $category) {
                if ($artifact -isnot [System.IO.DirectoryInfo] -or $artifact.Name.StartsWith('.', [System.StringComparison]::Ordinal)) { continue }
                Assert-ReadableDirectory $artifact.FullName
                if ([System.IO.File]::Exists([System.IO.Path]::Combine($artifact.FullName, $marker))) {
                    Assert-ReadableTree $artifact.FullName
                }
            }
        }
    }
}

try {
    Assert-ReadableSources
}
catch {
    Stop-Install $_.Exception.Message
}

try {
    $records = Read-Manifest
}
catch {
    Stop-Install $_.Exception.Message
}
$gone = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)

function Test-HasRemainingChildren([string]$Dest) {
    $directory = New-Object System.IO.DirectoryInfo (Get-DiskPath $Dest)
    foreach ($child in $directory.GetFileSystemInfos()) {
        if (-not $script:gone.Contains("$Dest/$($child.Name)")) { return $true }
    }
    $false
}

function Get-UninstallOutcome([string]$Kind, [string]$Dest, [string]$Value) {
    $path = Get-DiskPath $Dest
    $disk = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if (-not $disk) { return 'absent' }
    if (-not (Test-AncestorsAreRealDirectories $Dest)) { return 'keep (modified since install)' }
    $isLink = [bool]($disk.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
    if ($Kind -ceq 'file' -and -not $disk.PSIsContainer -and -not $isLink -and (Get-Sha256 $path) -ceq $Value) {
        return 'remove'
    }
    if ($Kind -ceq 'dir' -and $disk.PSIsContainer -and -not $isLink) {
        if (Test-HasRemainingChildren $Dest) { return 'keep (not empty)' }
        return 'remove'
    }
    'keep (modified since install)'
}

function Invoke-Discard([string]$Kind, [string]$Dest) {
    [void]$script:gone.Add($Dest)
    $path = Get-DiskPath $Dest
    Invoke-Write {
        if ($Kind -ceq 'dir') { [System.IO.Directory]::Delete($path) } else { Remove-File $path }
    }
}

function Invoke-Uninstall {
    if (-not (Test-Present $manifestPath)) {
        Write-Out "uninstall: nothing to uninstall; target $target"
        return 0
    }
    $dests = New-Object 'System.Collections.Generic.List[string]'
    $dests.AddRange([string[]]$script:records.Keys)
    $dests.Sort([System.StringComparer]::Ordinal)
    $dests.Reverse()
    $removes = 0
    $absents = 0
    $keeps = 0
    $modified = 0
    foreach ($dest in $dests) {
        $record = $script:records[$dest]
        $outcome = Get-UninstallOutcome $record[0] $dest $record[2]
        $verb = $outcome.Split(' ')[0]
        switch ($verb) {
            'remove' { Invoke-Discard $record[0] $dest; $removes += 1 }
            'absent' { $absents += 1 }
            'keep' {
                $keeps += 1
                if ($outcome -cne 'keep (not empty)') { $modified += 1 }
            }
        }
        if ($outcome.Contains(' ')) { Write-Out "${verb}: $dest $($outcome.Substring($verb.Length + 1))" }
        else { Write-Out "${verb}: $dest" }
    }
    $uninstallCounts = "$removes remove, $absents absent, $keeps keep"
    if ($dryRun) { Write-Out "dry run uninstall: $uninstallCounts; nothing written" }
    else { Write-Out "uninstall: $uninstallCounts; target $target" }
    Invoke-Write {
        [System.IO.File]::Delete($manifestPath)
        $script:records = New-OrdinalTable
    }
    if ($modified -gt 0) { 1 } else { 0 }
}

$outcomes = New-OrdinalTable
if (-not $uninstall) {
    $skippedDirectories = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
    try {
        Build-Plan
        foreach ($item in $plan) {
            if (Test-InsideSkippedDirectory $item.Dest $skippedDirectories) { continue }
            $outcome = Get-Outcome $item
            $outcomes[$item.Dest] = $outcome
            $isDirectoryItem = $item.Kind -ceq 'root' -or $item.Kind -ceq 'dir'
            if ($isDirectoryItem -and $outcome.StartsWith('skip', [System.StringComparison]::Ordinal)) { [void]$skippedDirectories.Add($item.Dest) }
        }
    }
    catch {
        Stop-Install $_.Exception.Message
    }
}

$counts = @{ create = 0; update = 0; unchanged = 0; present = 0; skip = 0 }
$exitCode = 0
$targetNote = ''

function Invoke-Install {
    if (-not [System.IO.Directory]::Exists($target)) {
        Invoke-Write {
            [void][System.IO.Directory]::CreateDirectory($target)
            $script:targetNote = '; target created'
        }
    }
    foreach ($item in $plan) {
        $outcome = $outcomes[$item.Dest]
        if (-not $outcome) { continue }
        $verb = $outcome.Split(' ')[0]
        if ($verb -ceq 'create' -or $verb -ceq 'update') {
            Invoke-Write {
                if ($verb -ceq 'update') { Remove-File (Get-DiskPath $item.Dest) }
                Invoke-Act $item
                Add-Record $item
            }
        }
        $counts[$verb] += 1
        Write-Out "${verb}: $($item.Dest)$($outcome.Substring($verb.Length))"
    }
    $installCounts = "$($counts.create) create, $($counts.update) update, $($counts.unchanged) unchanged, $($counts.present) present, $($counts.skip) skip"
    if ($dryRun) { Write-Out "dry run install: $installCounts; nothing written" }
    else { Write-Out "install: $installCounts; harness $harness, mode copy, lang $lang, target $target$targetNote" }
    if ($counts.skip -gt 0) { 1 } else { 0 }
}

try {
    if ($uninstall) { $exitCode = Invoke-Uninstall }
    else { $exitCode = Invoke-Install }
}
catch {
    [Console]::Error.Write("install: error: $($_.Exception.Message)`n")
    $exitCode = 2
}
finally {
    try { Invoke-Write { Write-Manifest } }
    catch {
        [Console]::Error.Write("install: error: cannot write the manifest: $($_.Exception.Message)`n")
        $exitCode = 2
    }
}

exit $exitCode
