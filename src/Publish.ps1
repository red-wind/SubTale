param(
    [Parameter(Mandatory=$true)][string]$Feed,
    [string]$Notes='',
    [string]$KeyFile=(Join-Path $env:LOCALAPPDATA 'SubTalePublisher\release.key'),
    [string]$OutputFolder=(Join-Path $PSScriptRoot ('..\dist\release-'+(Get-Date -Format 'yyyyMMdd-HHmmss')))
)
$ErrorActionPreference='Stop'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$publisher=Join-Path $PSScriptRoot '..\work\build\Publisher.exe'
$zip=Join-Path $PSScriptRoot '..\dist\SubTale-win-x64.zip'
& $compiler /nologo /target:exe /codepage:65001 /r:System.Web.Extensions.dll /r:System.Security.dll /r:System.IO.Compression.FileSystem.dll ('/out:'+$publisher) (Join-Path $PSScriptRoot 'Publisher.cs') (Join-Path $PSScriptRoot 'UpdateCore.cs')
if($LASTEXITCODE -ne 0){throw 'Could not compile publisher'}
if(!$Notes){$Notes='SubTale'}
& $publisher $zip $OutputFolder $Feed $KeyFile $Notes
if($LASTEXITCODE -ne 0){throw 'Could not prepare release'}
