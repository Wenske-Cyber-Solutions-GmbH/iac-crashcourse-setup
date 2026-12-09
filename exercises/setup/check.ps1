# Setup check. Keep this file plain ASCII and PowerShell 5.1 syntax, or Windows breaks it.

param(
    [string]$GitLabHost = '',
    [string]$ResourceGroup = '',
    [string]$SubscriptionId = ''
)

$ErrorActionPreference = 'Continue'

$ExpectedTofu = '1.13.10'
$InitTimeoutSec = 120
$GitLabTimeoutSec = 15
$AzTimeoutSec = 60
$VersionTimeoutSec = 30

$script:Failed = $false

function Write-Ok([string]$Step) {
    Write-Output ('OK ' + $Step)
}

function Write-Fail([string]$Step, [string]$Hint) {
    Write-Output ('ERROR ' + $Step + ': ' + $Hint)
    $script:Failed = $true
}

# Returns the path of a command, or $null if it does not exist.
function Resolve-Tool([string]$Name) {
    $cmd = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $cmd) {
        return $null
    }
    return $cmd.Source
}

# Runs a program with a timeout; its output goes to temp files, never to the screen.
function Invoke-WithTimeout {
    param(
        [string]$ToolPath,
        [string]$Arguments,
        [int]$TimeoutSec,
        [string]$WorkingDirectory
    )

    $outFile = [System.IO.Path]::GetTempFileName()
    $errFile = [System.IO.Path]::GetTempFileName()
    $result = New-Object PSObject -Property @{ TimedOut = $false; ExitCode = -1; StdOutFile = $outFile; CertError = $false }

    $file = $ToolPath
    $argLine = $Arguments
    $ext = [System.IO.Path]::GetExtension($ToolPath).ToLowerInvariant()
    if ($ext -eq '.cmd' -or $ext -eq '.bat') {
        # az is a .cmd file on Windows
        $file = $env:ComSpec
        $argLine = '/d /c ""' + $ToolPath + '" ' + $Arguments + '"'
    }

    $startArgs = @{
        FilePath               = $file
        ArgumentList           = $argLine
        NoNewWindow            = $true
        PassThru               = $true
        RedirectStandardOutput = $outFile
        RedirectStandardError  = $errFile
    }
    if ($WorkingDirectory) {
        $startArgs['WorkingDirectory'] = $WorkingDirectory
    }

    try {
        $proc = Start-Process @startArgs
        # Windows PowerShell 5.1: without a cached handle ExitCode can come back $null.
        $null = $proc.Handle
        $finished = $proc.WaitForExit($TimeoutSec * 1000)
        if (-not $finished) {
            $result.TimedOut = $true
            # kill the whole process tree (cmd.exe -> az -> python)
            & taskkill.exe /T /F /PID $proc.Id 2>&1 | Out-Null
            try { $proc.Kill() } catch { }
        }
        else {
            $proc.WaitForExit()
            $result.ExitCode = $proc.ExitCode
        }
    }
    catch {
        $result.ExitCode = -1
    }
    finally {
        # Only a yes/no flag is kept; the text itself is never printed.
        $seen = Select-String -Path $outFile, $errFile -Pattern 'x509|certificate' -Quiet -ErrorAction SilentlyContinue
        if ($seen) {
            $result.CertError = $true
        }
        Remove-Item -Path $errFile -Force -ErrorAction SilentlyContinue
    }
    return $result
}

if ([string]::IsNullOrEmpty($GitLabHost) -or [string]::IsNullOrEmpty($ResourceGroup) -or [string]::IsNullOrEmpty($SubscriptionId)) {
    Write-Output 'ERROR usage: Please call it like this: .\check.ps1 -GitLabHost <gitlab-host> -ResourceGroup <resource-group> -SubscriptionId <subscription-id>'
    exit 2
}
if ($GitLabHost -notmatch '^[A-Za-z0-9.:-]+$') {
    Write-Output 'ERROR usage: The GitLab host may only contain letters, digits, dots, colons and hyphens (without https://).'
    exit 2
}
if ($ResourceGroup -notmatch '^[A-Za-z0-9._()-]+$') {
    Write-Output 'ERROR usage: The resource group name contains invalid characters.'
    exit 2
}
if ($SubscriptionId -notmatch '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$') {
    Write-Output 'ERROR usage: The subscription ID does not have the form 00000000-0000-0000-0000-000000000000 (see invitation).'
    exit 2
}

$tofuPath = Resolve-Tool 'tofu'
$azPath = Resolve-Tool 'az'

# --- Step 1: tofu version ---------------------------------------------------
$step = 'tofu version'
if ($null -eq $tofuPath) {
    Write-Fail $step ('tofu not found. Please install OpenTofu ' + $ExpectedTofu + ' (see README) and open a new terminal.')
}
else {
    $r = Invoke-WithTimeout -ToolPath $tofuPath -Arguments 'version' -TimeoutSec $VersionTimeoutSec
    $firstLine = ''
    $lines = Get-Content -Path $r.StdOutFile -ErrorAction SilentlyContinue
    if ($null -ne $lines) {
        $firstLine = (@($lines))[0]
        $firstLine = ($firstLine -replace '[^A-Za-z0-9. _-]', '')
    }
    Remove-Item -Path $r.StdOutFile -Force -ErrorAction SilentlyContinue
    if ($r.TimedOut) {
        Write-Fail $step ('no response within ' + $VersionTimeoutSec + ' seconds. Please check whether a proxy or security software blocks tofu.')
    }
    elseif ($r.ExitCode -ne 0) {
        Write-Fail $step ('tofu version ended with exit code ' + $r.ExitCode + '. Please check the installation.')
    }
    elseif ($firstLine -match ('^OpenTofu v' + [regex]::Escape($ExpectedTofu) + '( |$)')) {
        Write-Ok $step
    }
    else {
        Write-Fail $step ('found: ''' + $firstLine + ''', expected: OpenTofu v' + $ExpectedTofu + '. Please install exactly this version.')
    }
}

# --- Step 2: az account show ------------------------------------------------
$step = 'az account show'
if ($null -eq $azPath) {
    Write-Fail $step 'az not found. Please install Azure CLI 2.76 or newer (see README).'
}
else {
    $r = Invoke-WithTimeout -ToolPath $azPath -Arguments ('account show --subscription ' + $SubscriptionId) -TimeoutSec $AzTimeoutSec
    Remove-Item -Path $r.StdOutFile -Force -ErrorAction SilentlyContinue
    if ($r.TimedOut) {
        Write-Fail $step ('no response within ' + $AzTimeoutSec + ' seconds. Please check the proxy settings.')
    }
    elseif ($r.ExitCode -eq 0) {
        Write-Ok $step
    }
    else {
        Write-Fail $step 'not signed in, or the subscription from the invitation is not visible for this sign-in. Please run ''az login --tenant <Sandbox-Tenant-ID>'' (see README) and check the subscription ID.'
    }
}

# --- Step 3: az group show --------------------------------------------------
$step = 'az group show'
if ($null -eq $azPath) {
    Write-Fail $step 'az not found (see previous step).'
}
else {
    $r = Invoke-WithTimeout -ToolPath $azPath -Arguments ('group show --subscription ' + $SubscriptionId + ' --name ' + $ResourceGroup + ' --query name --output tsv') -TimeoutSec $AzTimeoutSec
    Remove-Item -Path $r.StdOutFile -Force -ErrorAction SilentlyContinue
    if ($r.TimedOut) {
        Write-Fail $step ('no response within ' + $AzTimeoutSec + ' seconds. Please check the proxy settings.')
    }
    elseif ($r.ExitCode -eq 0) {
        Write-Ok $step
    }
    else {
        Write-Fail $step ('resource group ''' + $ResourceGroup + ''' cannot be read in the given subscription. Please check the name, the subscription ID and the sign-in (correct account).')
    }
}

# --- Step 4: tofu init (azurerm download) -------------------------------------
$step = 'tofu init'
if ($null -eq $tofuPath) {
    Write-Fail $step 'tofu not found (see first step).'
}
else {
    $initDir = Join-Path ([System.IO.Path]::GetTempPath()) ('course-check-' + [guid]::NewGuid().ToString('N'))
    try {
        New-Item -ItemType Directory -Path $initDir -Force | Out-Null
        $mainTf = @(
            'terraform {',
            '  required_providers {',
            '    azurerm = {',
            '      source  = "hashicorp/azurerm"',
            '      version = "~> 4.81"',
            '    }',
            '  }',
            '}',
            ''
        ) -join "`n"
        # UTF-8 without byte order mark
        [System.IO.File]::WriteAllText((Join-Path $initDir 'main.tf'), $mainTf, (New-Object System.Text.UTF8Encoding($false)))

        $env:TF_IN_AUTOMATION = '1'
        $r = Invoke-WithTimeout -ToolPath $tofuPath -Arguments 'init -input=false -no-color' -TimeoutSec $InitTimeoutSec -WorkingDirectory $initDir
        Remove-Item -Path $r.StdOutFile -Force -ErrorAction SilentlyContinue
        if ($r.TimedOut) {
            Write-Fail $step ('not finished within ' + $InitTimeoutSec + ' seconds. The provider download is probably blocked by the proxy (registry.opentofu.org, github.com).')
        }
        elseif ($r.ExitCode -eq 0) {
            Write-Ok $step
        }
        elseif ($r.CertError) {
            Write-Fail $step 'Certificate problem: a company proxy probably inspects HTTPS traffic (TLS inspection) with its own root certificate. Please ask your IT for the root CA file (see README) and send us this ERROR line.'
        }
        else {
            Write-Fail $step ('provider download failed (exit code ' + $r.ExitCode + '). Please check the proxy allow list for registry.opentofu.org and github.com.')
        }
    }
    catch {
        Write-Fail $step 'the test could not run (temporary directory or start of tofu).'
    }
    finally {
        Remove-Item -Path $initDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# --- Step 5: GitLab over HTTPS ------------------------------------------------
$step = 'GitLab reachable'
$url = 'https://' + $GitLabHost + '/users/sign_in'
$job = $null
try {
    # A job gives a hard overall timeout (DNS and proxy handshakes included).
    $job = Start-Job -ArgumentList $url, $GitLabTimeoutSec -ScriptBlock {
        param($Url, $TimeoutSec)
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        # use the system proxy and the current Windows login for proxy authentication
        [Net.WebRequest]::DefaultWebProxy.Credentials = [Net.CredentialCache]::DefaultCredentials
        try {
            Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec -MaximumRedirection 0 | Out-Null
            'ANSWER'
        }
        catch {
            # An HTTP error status or a redirect still means that GitLab answered.
            if ($null -ne $_.Exception.Response) {
                'ANSWER'
            }
            elseif ($_.Exception.ToString() -match 'x509|certificate|SSL|TLS|trust relationship') {
                'CERT'
            }
            else {
                'NOANSWER'
            }
        }
    }
    $done = Wait-Job -Job $job -Timeout $GitLabTimeoutSec
    if ($null -eq $done) {
        Write-Fail $step ('no response from ' + $GitLabHost + ' within ' + $GitLabTimeoutSec + ' seconds. Please check the network and proxy.')
    }
    else {
        $answer = Receive-Job -Job $job -ErrorAction SilentlyContinue
        if (@($answer) -contains 'ANSWER') {
            Write-Ok $step
        }
        elseif (@($answer) -contains 'CERT') {
            Write-Fail $step 'Certificate problem: a company proxy probably inspects HTTPS traffic (TLS inspection) with its own root certificate. Please ask your IT for the root CA file (see README) and send us this ERROR line.'
        }
        else {
            Write-Fail $step ($GitLabHost + ' is not reachable over HTTPS. Please check the network, proxy and host name.')
        }
    }
}
catch {
    Write-Fail $step 'the test could not run.'
}
finally {
    if ($null -ne $job) {
        Stop-Job -Job $job -ErrorAction SilentlyContinue
        Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
    }
}

if ($script:Failed) {
    exit 1
}
exit 0
