<#
.SYNOPSIS
Install or remove Werk for Codex, Antigravity, and Grok Build on Windows.

.DESCRIPTION
Places a ws.cmd launcher in WERK_BIN_DIR (default: $env:LOCALAPPDATA\werk\bin)
and wires each selected harness using NTFS directory junctions (no Administrator
rights or Developer Mode required). Never overwrites an unrelated file.
#>
[CmdletBinding()]
param(
    [switch]$Codex,
    [switch]$Antigravity,
    [switch]$Grok,
    [switch]$All,
    [switch]$DryRun,
    [switch]$Uninstall,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

if ($Help) {
    @"
Usage: pwsh scripts/install.ps1 [-Codex] [-Antigravity] [-Grok] [-All] [-DryRun] [-Uninstall]

Options:
  -Codex        Install Werk skills, reviewer agent, and hooks for Codex
  -Antigravity  Install Werk native plugin into ~\.gemini\config\plugins\werk
  -Grok         Install Werk plugin into ~\.grok\plugins\werk
  -All          Install for Codex, Antigravity, and Grok Build
  -DryRun       Show planned actions without changing files
  -Uninstall    Remove junctions and wrappers created by this installer
  -Help         Show this help
"@
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..")).Path
$PluginDir = Join-Path $RepoRoot "plugins\werk"

$HomeDir = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
$BinDir = if ($env:WERK_BIN_DIR) { $env:WERK_BIN_DIR } elseif ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "werk\bin" } else { Join-Path $HomeDir ".local\bin" }

$Harnesses = @()
if ($All) {
    $Harnesses = @("codex", "antigravity", "grok")
} else {
    if ($Codex) { $Harnesses += "codex" }
    if ($Antigravity) { $Harnesses += "antigravity" }
    if ($Grok) { $Harnesses += "grok" }
}
if ($Harnesses.Count -eq 0) {
    $Harnesses = @("codex", "antigravity", "grok")
}

$Marker = "werk-installer-managed"

function Test-ReparsePoint {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $item = Get-Item -LiteralPath $Path -Force
    return [bool]($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
}

function Link-Directory {
    param([string]$Src, [string]$Dst)
    if (Test-Path -LiteralPath $Dst) {
        if (-not (Test-ReparsePoint $Dst)) {
            [Console]::Error.WriteLine("skip (exists, not a junction): $Dst")
            return
        }
        if ($DryRun) {
            Write-Output "would link: $Dst -> $Src"
            return
        }
        [System.IO.Directory]::Delete($Dst, $false)
    } elseif ($DryRun) {
        Write-Output "would link: $Dst -> $Src"
        return
    }
    $parent = Split-Path -Parent $Dst
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    New-Item -ItemType Junction -Path $Dst -Target $Src | Out-Null
    Write-Output "linked: $Dst -> $Src"
}

function Unlink-Directory {
    param([string]$Dst)
    if (-not (Test-ReparsePoint $Dst)) {
        return
    }
    if ($DryRun) {
        Write-Output "would remove: $Dst"
        return
    }
    [System.IO.Directory]::Delete($Dst, $false)
    Write-Output "removed: $Dst"
}

function Install-ManagedFile {
    param([string]$Src, [string]$Dst)
    if (Test-Path -LiteralPath $Dst) {
        if (Test-ReparsePoint $Dst) {
            if ($DryRun) {
                Write-Output "would link: $Dst -> $Src"
                return
            }
            Remove-Item -LiteralPath $Dst -Force
        } else {
            $existing = Get-Content -LiteralPath $Dst -Raw -ErrorAction SilentlyContinue
            $source = Get-Content -LiteralPath $Src -Raw -ErrorAction SilentlyContinue
            if ($existing -ne $source) {
                [Console]::Error.WriteLine("skip (exists, not managed by werk): $Dst")
                return
            }
            if ($DryRun) {
                Write-Output "would copy: $Dst <- $Src"
                return
            }
        }
    } elseif ($DryRun) {
        Write-Output "would copy: $Dst <- $Src"
        return
    }
    $parent = Split-Path -Parent $Dst
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    Copy-Item -LiteralPath $Src -Destination $Dst -Force
    Write-Output "copied: $Dst <- $Src"
}

function Remove-ManagedFile {
    param([string]$Src, [string]$Dst)
    if (-not (Test-Path -LiteralPath $Dst)) {
        return
    }
    if (Test-ReparsePoint $Dst) {
        if ($DryRun) { Write-Output "would remove: $Dst"; return }
        Remove-Item -LiteralPath $Dst -Force
        Write-Output "removed: $Dst"
        return
    }
    $existing = Get-Content -LiteralPath $Dst -Raw -ErrorAction SilentlyContinue
    $source = Get-Content -LiteralPath $Src -Raw -ErrorAction SilentlyContinue
    if ($existing -ne $source) {
        return
    }
    if ($DryRun) { Write-Output "would remove: $Dst"; return }
    Remove-Item -LiteralPath $Dst -Force
    Write-Output "removed: $Dst"
}

function Install-WsBin {
    $wsCmdDst = Join-Path $BinDir "ws.cmd"
    $wsCmdSrc = Join-Path $PluginDir "bin\ws.cmd"
    $wrapper = "@echo off`r`n:: $Marker`r`ncall `"$wsCmdSrc`" %*`r`nexit /b %errorlevel%`r`n"
    if ($Uninstall) {
        if (Test-Path -LiteralPath $wsCmdDst) {
            $content = Get-Content -LiteralPath $wsCmdDst -Raw -ErrorAction SilentlyContinue
            if ($content -and $content.Contains($Marker)) {
                if ($DryRun) {
                    Write-Output "would remove: $wsCmdDst"
                } else {
                    Remove-Item -LiteralPath $wsCmdDst -Force
                    Write-Output "removed: $wsCmdDst"
                }
            }
        }
        return
    }
    if (Test-Path -LiteralPath $wsCmdDst) {
        $content = Get-Content -LiteralPath $wsCmdDst -Raw -ErrorAction SilentlyContinue
        if (-not ($content -and $content.Contains($Marker))) {
            [Console]::Error.WriteLine("skip (exists, not managed by werk): $wsCmdDst")
            return
        }
    }
    if ($DryRun) {
        Write-Output "would write: $wsCmdDst -> $wsCmdSrc"
        return
    }
    if (-not (Test-Path -LiteralPath $BinDir)) {
        New-Item -ItemType Directory -Path $BinDir -Force | Out-Null
    }
    [System.IO.File]::WriteAllText($wsCmdDst, $wrapper, [System.Text.Encoding]::ASCII)
    Write-Output "installed: $wsCmdDst -> $wsCmdSrc"
}

function Handle-Codex {
    $skillsRoot = if ($env:CODEX_SKILLS_DIR) { $env:CODEX_SKILLS_DIR } else { Join-Path $HomeDir ".agents\skills" }
    $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HomeDir ".codex" }
    $agentsRoot = Join-Path $codexHome "agents"
    $hooksDst = Join-Path $codexHome "werk-hooks.json"
    $skillsDir = Join-Path $PluginDir "skills"
    Get-ChildItem -LiteralPath $skillsDir -Directory | ForEach-Object {
        $dst = Join-Path $skillsRoot ("werk-" + $_.Name)
        if ($Uninstall) {
            Unlink-Directory $dst
        } else {
            Link-Directory $_.FullName $dst
        }
    }
    $reviewerSrc = Join-Path $PluginDir "agents\reviewer.toml"
    $reviewerDst = Join-Path $agentsRoot "werk-reviewer.toml"
    $hooksSrc = Join-Path $PluginDir "hooks\hooks-codex.json"
    if ($Uninstall) {
        Remove-ManagedFile $reviewerSrc $reviewerDst
        Remove-ManagedFile $hooksSrc $hooksDst
    } else {
        Install-ManagedFile $reviewerSrc $reviewerDst
        Install-ManagedFile $hooksSrc $hooksDst
    }
}

function Handle-Antigravity {
    $configDir = if ($env:ANTIGRAVITY_CONFIG_DIR) { $env:ANTIGRAVITY_CONFIG_DIR } else { Join-Path $HomeDir ".gemini\config" }
    $pluginDst = Join-Path $configDir "plugins\werk"
    if ($Uninstall) {
        Unlink-Directory $pluginDst
    } else {
        Link-Directory $PluginDir $pluginDst
    }
}

function Handle-Grok {
    $grokHome = if ($env:GROK_HOME) { $env:GROK_HOME } else { Join-Path $HomeDir ".grok" }
    $pluginDst = Join-Path $grokHome "plugins\werk"
    if ($Uninstall) {
        Unlink-Directory $pluginDst
    } else {
        Link-Directory $PluginDir $pluginDst
    }
}

Install-WsBin

foreach ($h in $Harnesses) {
    switch ($h) {
        "codex" { Handle-Codex }
        "antigravity" { Handle-Antigravity }
        "grok" { Handle-Grok }
    }
}

if (-not $Uninstall -and -not $DryRun) {
    $pathParts = ($env:PATH -split ';') | ForEach-Object { $_.TrimEnd('\') }
    if ($pathParts -notcontains $BinDir.TrimEnd('\')) {
        Write-Output "Note: add $BinDir to your PATH so ws is available in every shell."
    }
}
