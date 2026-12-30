param([string]$OutputFolder=(Join-Path $PSScriptRoot '..\work\build'),[switch]$Verify)
$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $framework 'csc.exe'
$refs = @("WPF\PresentationFramework.dll","WPF\PresentationCore.dll","WPF\WindowsBase.dll","System.Xaml.dll","System.Web.Extensions.dll") | ForEach-Object { '/r:'+(Join-Path $framework $_) }
$common=@('/nologo','/optimize+','/codepage:65001','/platform:x64',('/resource:'+(Join-Path $PSScriptRoot 'Main.xaml')+',Main.xaml'))+$refs
$common+=@('/resource:'+(Join-Path $PSScriptRoot 'Theme.xaml')+',Theme.xaml')
$common+=@('/resource:'+(Join-Path $PSScriptRoot 'Models.xaml')+',Models.xaml')
$common+=@('/resource:'+(Join-Path $PSScriptRoot 'Series.xaml')+',Series.xaml')
$common+=@('/resource:'+(Join-Path $PSScriptRoot 'Proof.xaml')+',Proof.xaml')
$common+=@('/resource:'+(Join-Path $PSScriptRoot 'app\languages.json')+',languages.json')

$source=@((Join-Path $PSScriptRoot 'Window.cs'),(Join-Path $PSScriptRoot 'Portable.cs'),(Join-Path $PSScriptRoot 'Models.cs'),(Join-Path $PSScriptRoot 'Lang.cs'))
$source+=@((Join-Path $PSScriptRoot 'Updates.cs'),(Join-Path $PSScriptRoot 'UpdateCore.cs'))
$source+=@((Join-Path $PSScriptRoot 'Shell.cs'),(Join-Path $PSScriptRoot 'History.cs'),(Join-Path $PSScriptRoot 'SeriesDialog.cs'),(Join-Path $PSScriptRoot 'Proof.cs'),(Join-Path $PSScriptRoot 'BatchTools.cs'),(Join-Path $PSScriptRoot 'Queue.cs'),(Join-Path $PSScriptRoot 'ExplorerFolder.cs'))
New-Item -ItemType Directory -Force -Path $OutputFolder | Out-Null
$makeIcon=Join-Path $OutputFolder 'BuildIcon.exe'
$icon=Join-Path $OutputFolder 'SubTale.ico'
& $compiler /nologo /target:exe /codepage:65001 @refs ('/out:'+$makeIcon) (Join-Path $PSScriptRoot 'BuildIcon.cs')
if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
& $makeIcon (Join-Path $PSScriptRoot 'Main.xaml') $icon
if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
& $compiler @common '/target:winexe' ('/win32icon:'+$icon) ('/out:'+(Join-Path $OutputFolder 'SubTale.exe')) @source
if($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $compiler /nologo /target:winexe /platform:x64 /codepage:65001 @refs ('/out:'+(Join-Path $OutputFolder 'UpdateHost.exe')) (Join-Path $PSScriptRoot 'UpdateCore.cs') (Join-Path $PSScriptRoot 'ExplorerFolder.cs') (Join-Path $PSScriptRoot 'UpdateHost.cs')
if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
if($Verify) {
 $test=Join-Path $OutputFolder 'Smoke.exe'
 & $compiler @common /target:exe /main:Smoke ('/out:'+$test) @source (Join-Path $PSScriptRoot 'tests\Smoke.cs')
 if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
 $env:SUBTALE_UI='zh'
 & $test (Join-Path $OutputFolder 'home.png')
 if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
 & $test (Join-Path $OutputFolder 'queue.png') (Join-Path $PSScriptRoot 'tests\sample.en.srt')
 if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
 $env:SUBTALE_UI='en'
 & $test (Join-Path $OutputFolder 'english.png')
 if($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
}
