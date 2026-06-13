#!/usr/bin/env pwsh
# Common PowerShell functions analogous to common.sh

function Get-RepoRoot {
    try {
        $result = git rev-parse --show-toplevel 2>$null
        if ($LASTEXITCODE -eq 0) {
            return $result
        }
    } catch {
        # Git command failed
    }
    
    # Fall back to script location for non-git repos
    return (Resolve-Path (Join-Path $PSScriptRoot "../../..")).Path
}

function Get-LatestFeatureFromSpecs {
    $repoRoot = Get-RepoRoot
    $specsDir = Join-Path $repoRoot "specs"

    if (-not (Test-Path $specsDir)) { return $null }

    # Pick the feature dir with the highest numeric prefix; break ties by
    # most-recently-modified so duplicate prefixes (e.g. two 001-* dirs)
    # resolve to the active one.
    $candidate = Get-ChildItem -Path $specsDir -Directory |
        Where-Object { $_.Name -match '^(\d{3})-' } |
        Sort-Object @{Expression = { [int]($_.Name -replace '^(\d{3}).*','$1') }; Descending = $true},
                    @{Expression = 'LastWriteTime'; Descending = $true} |
        Select-Object -First 1

    if ($candidate) { return $candidate.Name }
    return $null
}

function Get-CurrentBranch {
    # 1. Explicit override always wins
    if ($env:SPECIFY_FEATURE) {
        return $env:SPECIFY_FEATURE
    }

    # 2. Use git branch only if it follows the feature-branch convention
    try {
        $gitBranch = git rev-parse --abbrev-ref HEAD 2>$null
        if ($LASTEXITCODE -eq 0 -and $gitBranch -match '^\d{3}-') {
            return $gitBranch
        }
    } catch {
        # Git command failed
    }

    # 3. Fall back to the latest specs/NNN-<name> directory (works for git
    #    repos checked out on main/master and for non-git repos alike)
    $latestFeature = Get-LatestFeatureFromSpecs
    if ($latestFeature) {
        return $latestFeature
    }

    # 4. Final fallback
    return "main"
}

function Test-HasGit {
    try {
        git rev-parse --show-toplevel 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Test-FeatureBranch {
    param(
        [string]$Branch,
        [bool]$HasGit = $true
    )

    # A resolved feature name (NNN-...) is always valid. Get-CurrentBranch
    # resolves these from SPECIFY_FEATURE, the git branch, or the latest
    # specs/ directory.
    if ($Branch -match '^\d{3}-') {
        return $true
    }

    # No feature could be resolved. Surface a clear, actionable message.
    Write-Output "ERROR: Could not resolve a feature. Current value: $Branch"
    Write-Output "Either checkout a feature branch (e.g. 001-feature-name),"
    Write-Output "set `$env:SPECIFY_FEATURE = '001-feature-name', or run /sp.specify."
    return $false
}

function Get-FeatureDir {
    param([string]$RepoRoot, [string]$Branch)
    Join-Path $RepoRoot "specs/$Branch"
}

function Get-FeaturePathsEnv {
    $repoRoot = Get-RepoRoot
    $currentBranch = Get-CurrentBranch
    $hasGit = Test-HasGit
    $featureDir = Get-FeatureDir -RepoRoot $repoRoot -Branch $currentBranch
    
    [PSCustomObject]@{
        REPO_ROOT     = $repoRoot
        CURRENT_BRANCH = $currentBranch
        HAS_GIT       = $hasGit
        FEATURE_DIR   = $featureDir
        FEATURE_SPEC  = Join-Path $featureDir 'spec.md'
        IMPL_PLAN     = Join-Path $featureDir 'plan.md'
        TASKS         = Join-Path $featureDir 'tasks.md'
        RESEARCH      = Join-Path $featureDir 'research.md'
        DATA_MODEL    = Join-Path $featureDir 'data-model.md'
        QUICKSTART    = Join-Path $featureDir 'quickstart.md'
        CONTRACTS_DIR = Join-Path $featureDir 'contracts'
    }
}

function Test-FileExists {
    param([string]$Path, [string]$Description)
    if (Test-Path -Path $Path -PathType Leaf) {
        Write-Output "  ✓ $Description"
        return $true
    } else {
        Write-Output "  ✗ $Description"
        return $false
    }
}

function Test-DirHasFiles {
    param([string]$Path, [string]$Description)
    if ((Test-Path -Path $Path -PathType Container) -and (Get-ChildItem -Path $Path -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer } | Select-Object -First 1)) {
        Write-Output "  ✓ $Description"
        return $true
    } else {
        Write-Output "  ✗ $Description"
        return $false
    }
}

