param([string]$Inventory, [string]$GameDir, [string]$LSLibDir, [string]$Output)
# Reads text resources (stats .txt, .lsx, .xaml) out of game PAKs in one LSLib
# process and writes one JSON line per file: {package, resource, text}.
# Binary .lsf resources are converted to LSX text on the way.
$ErrorActionPreference = 'Stop'
[Reflection.Assembly]::LoadFrom((Join-Path $LSLibDir 'Newtonsoft.Json.dll')) | Out-Null
[Reflection.Assembly]::LoadFrom((Join-Path $LSLibDir 'LSLib.dll')) | Out-Null
$rows = Get-Content -LiteralPath $Inventory -Raw | ConvertFrom-Json
$game = [LSLib.LS.Enums.Game]::BaldursGate3
$loadParams = [LSLib.LS.ResourceLoadParameters]::FromGameVersion($game)
$lsxVersion = [LSLib.LS.ResourceConversionParameters]::FromGameVersion($game).LSX
function ConvertTo-LsxText([System.IO.MemoryStream]$mem) {
    $mem.Position = 0
    $res = [LSLib.LS.ResourceUtils]::LoadResource($mem, [LSLib.LS.Enums.ResourceFormat]::LSF, $loadParams)
    $out = [System.IO.MemoryStream]::new()
    try {
        $w = [LSLib.LS.LSXWriter]::new($out)
        $w.Version = $lsxVersion
        $w.PrettyPrint = $true
        $w.Write($res)
        return [System.Text.Encoding]::UTF8.GetString($out.ToArray())
    } finally { $out.Dispose() }
}
$writer = [System.IO.StreamWriter]::new($Output, $false, [System.Text.UTF8Encoding]::new($false))
try {
    foreach ($group in ($rows | Group-Object package)) {
        $pkg = [LSLib.LS.PackageReader]::new().Read((Join-Path (Join-Path $GameDir 'Data') $group.Name), $false)
        try {
            $selected = @{}
            foreach ($row in $group.Group) { $selected[$row.resource] = $true }
            foreach ($entry in $pkg.Files) {
                $path = $entry.Name.Replace('\', '/')
                if (-not $selected.ContainsKey($path)) { continue }
                $stream = $entry.CreateContentReader()
                $mem = [System.IO.MemoryStream]::new()
                try {
                    $stream.CopyTo($mem)
                    $record = [Newtonsoft.Json.Linq.JObject]::new()
                    $record.Add('package', [Newtonsoft.Json.Linq.JValue]::new([string]$group.Name))
                    $record.Add('resource', [Newtonsoft.Json.Linq.JValue]::new([string]$path))
                    if ($path.EndsWith('.lsf', [StringComparison]::OrdinalIgnoreCase)) { $text = ConvertTo-LsxText $mem }
                    else { $text = [System.Text.Encoding]::UTF8.GetString($mem.ToArray()) }
                    $record.Add('text', [Newtonsoft.Json.Linq.JValue]::new([string]$text))
                    $writer.WriteLine($record.ToString([Newtonsoft.Json.Formatting]::None))
                    $selected.Remove($path)
                } finally { $stream.Dispose(); $mem.Dispose() }
            }
            if ($selected.Count -ne 0) { throw 'Selected resources were not extracted' }
        } finally { $pkg.Dispose() }
    }
} finally { $writer.Dispose() }
