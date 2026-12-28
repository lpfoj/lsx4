[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ApkPath,

    [Parameter(Mandatory = $true)]
    [string]$DeviceId,

    [ValidateSet('app.lsx4.android', 'com.jetcalls.lsx4', 'com.jetcalls.lsx4.gold')]
    [string]$PackageName = 'app.lsx4.android',

    [string]$Aapt2Path,

                                                                                   
    [ValidatePattern('^(?:\d{1,3}\.){3}\d{1,3}:\d{1,5}$')]
    [string]$VivoTcpTarget,

    [ValidateRange(15, 600)]
    [int]$TimeoutSeconds = 180,

                                                                           
                                                                              
    [switch]$LocalOnly,

    [string]$DiagnosticsDirectory,

    [switch]$NoStreaming,

                                                                        
    [switch]$SharedFileInstall
)

$ErrorActionPreference = 'Stop'

$expectedDeviceId = '10AG263F1B001HM'
$expectedPackage = $PackageName
$installerPackage = 'com.android.packageinstaller'
if ($DeviceId -cne $expectedDeviceId) {
    throw "This installer helper is restricted to the dedicated Vivo $expectedDeviceId"
}

$wirelessAdbSerialPattern =
    '^adb-10AG263F1B001HM-[A-Za-z0-9]+(?: \([0-9]+\))?\._adb-tls-connect\._tcp$'
$adbTarget = if ([string]::IsNullOrWhiteSpace($env:ADB_SERIAL)) {
    $DeviceId
} else {
    $env:ADB_SERIAL
}
if ($adbTarget -cne $expectedDeviceId -and
    $adbTarget -cnotmatch $wirelessAdbSerialPattern -and
    ([string]::IsNullOrWhiteSpace($VivoTcpTarget) -or $adbTarget -cne $VivoTcpTarget)) {
    throw "ADB_SERIAL is not an approved transport for the dedicated Vivo $expectedDeviceId"
}

$adb = (Get-Command adb -ErrorAction Stop).Source
$python = (Get-Command python -ErrorAction Stop).Source
$workspaceRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$agentchat = Join-Path $workspaceRoot 'agentchat\agentchat.py'
if (-not $LocalOnly -and -not (Test-Path -LiteralPath $agentchat -PathType Leaf)) {
    throw "AgentChat helper not found: $agentchat"
}
$agentRoom = 'увеличить fps'
$agentTarget = 'device:vivo'
$agentAdbTarget = "adb:$expectedDeviceId"
$deviceActionSequence = 0
$resolvedApk = (Resolve-Path -LiteralPath $ApkPath -ErrorAction Stop).Path
if ([string]::IsNullOrWhiteSpace($Aapt2Path)) {
    $sdkBuildTools = Join-Path (Split-Path (Split-Path $adb -Parent) -Parent) 'build-tools'
    $aaptCandidates = @(Get-ChildItem -LiteralPath $sdkBuildTools -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^\d+\.\d+\.\d+$' } |
        Sort-Object { [version]$_.Name } -Descending |
        ForEach-Object { Join-Path $_.FullName 'aapt2.exe' } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })
    if ($aaptCandidates.Count -eq 0) { throw 'APK package verification requires -Aapt2Path or SDK build-tools beside adb' }
    $Aapt2Path = $aaptCandidates[0]
}
$Aapt2Path = (Resolve-Path -LiteralPath $Aapt2Path -ErrorAction Stop).Path
$apkBadging = @(& $Aapt2Path dump badging $resolvedApk 2>&1)
if ($LASTEXITCODE -ne 0) { throw 'Could not verify APK package identity; installation refused' }
$apkPackageLines = @($apkBadging | Where-Object { "$_" -match "^package: name='([^']+)'" })
if ($apkPackageLines.Count -ne 1 -or
    "$($apkPackageLines[0])" -notmatch "^package: name='([^']+)'" -or
    $matches[1] -cne $expectedPackage) {
    throw "APK package does not match requested package $expectedPackage; installation refused"
}
Write-Output "APK package identity verified: $expectedPackage"
$tempBase = Join-Path ([IO.Path]::GetTempPath()) ("lsx4-adb-install-" + [guid]::NewGuid())
$stdoutPath = "$tempBase.out"
$stderrPath = "$tempBase.err"
$diagnosticSequence = 0
if ($DiagnosticsDirectory) {
    $DiagnosticsDirectory = (Resolve-Path -LiteralPath $DiagnosticsDirectory -ErrorAction Stop).Path
    if (-not (Test-Path -LiteralPath $DiagnosticsDirectory -PathType Container)) {
        throw 'DiagnosticsDirectory must be an existing directory'
    }
}

function Assert-AgentChatDeviceLease {
    param([Parameter(Mandatory = $true)][string]$Action)

    if ($LocalOnly) { return }
    $script:deviceActionSequence++
    & $python $agentchat event --agent codex --room $agentRoom `
        --action $Action --target $agentTarget `
        --summary "install-vivo-apk device action $script:deviceActionSequence" |
        Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "AgentChat device event failed before $Action"
    }
    & $python $agentchat own --agent codex --room $agentRoom `
        --area $agentTarget | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "AgentChat device ownership failed before $Action"
    }
    & $python $agentchat own --agent codex --room $agentRoom `
        --area $agentAdbTarget | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "AgentChat physical ADB ownership failed before $Action"
    }
}

function Invoke-AdbDeviceAction {
    param(
        [Parameter(Mandatory = $true)][string]$Action,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [switch]$AllowFailure
    )

    Assert-AgentChatDeviceLease -Action $Action
    $output = @(& $adb -s $adbTarget @Arguments 2>$null)
    $status = $LASTEXITCODE
    if ($status -ne 0 -and -not $AllowFailure) {
        throw "adb action $Action failed with exit code $status"
    }
    return $output
}

$reportedSerial = ((Invoke-AdbDeviceAction `
    -Action 'adb-verify-ro-serialno' `
    -Arguments @('shell', 'getprop', 'ro.serialno')) -join "`n").Trim()
if ($reportedSerial -cne $expectedDeviceId) {
    throw "Dedicated Vivo identity mismatch: expected ro.serialno=$expectedDeviceId, actual=$reportedSerial"
}
Write-Output "Vivo device identity verified: adbTarget=$adbTarget ro.serialno=$reportedSerial"

$performancePreflight = Join-Path $PSScriptRoot 'preflight-vivo-performance-test.ps1'
if (-not (Test-Path -LiteralPath $performancePreflight -PathType Leaf)) {
    throw "Mandatory Vivo performance preflight not found: $performancePreflight"
}
Write-Output 'Running mandatory Vivo diagnostic cleanup before installation.'
$transportOptions = @{}
if ($VivoTcpTarget) { $transportOptions.VivoTcpTarget = $VivoTcpTarget }
& $performancePreflight -DeviceId $DeviceId -AdbTarget $adbTarget -CleanupOnly @transportOptions -LocalOnly:$LocalOnly

function Get-NodeByResourceId {
    param(
        [string]$Xml,
        [string]$ResourceId
    )

    foreach ($match in [regex]::Matches($Xml, '<node\b[^>]*>')) {
        if ($match.Value -match ('resource-id="' + [regex]::Escape($ResourceId) + '"')) {
            return $match.Value
        }
    }
    return $null
}

function Get-UiNodes {
    param([string]$Xml)

    return @(
        foreach ($match in [regex]::Matches($Xml, '<node\b[^>]*>')) {
            $match.Value
        }
    )
}

function Get-NodeSemanticText {
    param([string]$Node)

    $parts = @()
    foreach ($attributeName in @('text', 'content-desc', 'resource-id')) {
        $attribute = [regex]::Match(
            $Node,
            '(?:^|\s)' + [regex]::Escape($attributeName) + '="([^"]*)"')
        if (-not $attribute.Success -or
            [string]::IsNullOrWhiteSpace($attribute.Groups[1].Value)) {
            continue
        }

        $value = [System.Net.WebUtility]::HtmlDecode($attribute.Groups[1].Value)
        if ($attributeName -eq 'resource-id' -and $value -match ':id/(.+)$') {
            $value = $matches[1]
        }
        $parts += ($value -replace '[_-]+', ' ')
    }
    return ($parts -join ' ')
}

function Get-InstallerConsentNode {
    param([string]$Xml)

    $knownIds = @(
        'com.android.packageinstaller:id/deleted_file_state_cb',
        'com.android.packageinstaller:id/install_risk_checkbox',
        'com.android.packageinstaller:id/risk_checkbox',
        'com.android.packageinstaller:id/check_box',
        'com.android.packageinstaller:id/checkbox',
        'com.vivo.packageinstaller:id/deleted_file_state_cb',
        'com.vivo.packageinstaller:id/install_risk_checkbox'
    )
    foreach ($resourceId in $knownIds) {
        $node = Get-NodeByResourceId $Xml $resourceId
        if ($node -and $node -match 'enabled="true"' -and
            $node -match 'checkable="true"' -and
            $node -match 'checked="false"') {
            return $node
        }
    }

    $unchecked = @(
        Get-UiNodes $Xml | Where-Object {
            $_ -match 'checkable="true"' -and
            $_ -match 'checked="false"' -and
            $_ -match 'enabled="true"' -and
            $_ -match 'class="[^\"]*(?:CheckBox|Switch|CheckedTextView)"'
        }
    )
    $acknowledgementPattern = '(?i)(understand|agree|accept|risk|threat|security|unknown|install|\u043f\u043e\u043d\u0438\u043c\u0430\u044e|\u0441\u043e\u0433\u043b\u0430\u0441|\u043f\u0440\u0438\u043d\u044f\u0442\u044c|\u0440\u0438\u0441\u043a|\u0443\u0433\u0440\u043e\u0437|\u0431\u0435\u0437\u043e\u043f\u0430\u0441|\u043d\u0435\u0438\u0437\u0432\u0435\u0441\u0442|\u0443\u0441\u0442\u0430\u043d\u043e\u0432|\u7ee7\u7eed|\u5b89\u88c5|\u98ce\u9669|\u540c\u610f|\ud655\uc778|\ub3d9\uc758|\uc124\uce58|\uc704\ud5d8)'
    foreach ($node in $unchecked) {
        if ((Get-NodeSemanticText $node) -match $acknowledgementPattern) {
            return $node
        }
    }
    if ($unchecked.Count -eq 1) {
        return $unchecked[0]
    }
    return $null
}

function Get-InstallerPositiveButtonNode {
    param([string]$Xml)

                                                                               
    $allowNow = Get-NodeByResourceId $Xml 'android:id/button1'
    if ($allowNow -and $allowNow -match 'enabled="true"' -and
        $allowNow -match 'clickable="true"' -and
        $allowNow -match '(?:text|content-desc)="(?:Разрешить сейчас|Allow now)"') {
        return $allowNow
    }

    $knownIds = @(
        'android:id/button1',
        'android:id/button3',
        'com.android.packageinstaller:id/btn_continue',
        'com.android.packageinstaller:id/install_confirm_button',
        'com.android.packageinstaller:id/install_button',
        'com.android.packageinstaller:id/btn_install',
        'com.android.packageinstaller:id/button_install',
        'com.android.packageinstaller:id/continue_button',
        'com.vivo.packageinstaller:id/btn_continue',
        'com.vivo.packageinstaller:id/install_button'
    )
    $positivePattern = '(?i)(continue installation|continue|install|update|reinstall|proceed|\u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0438\u0442\u044c \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043a\u0443|\u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0438\u0442\u044c|\u0443\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u044c|\u043e\u0431\u043d\u043e\u0432\u0438\u0442\u044c|\u043f\u0435\u0440\u0435\u0443\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u044c|\u7ee7\u7eed\u5b89\u88c5|\u5b89\u88c5|\u7ee7\u7eed|\uc5c5\ub370\uc774\ud2b8|\uacc4\uc18d|\uc124\uce58)'
    $negativePattern = '(?i)(open|launch|cancel|not now|do not install|don''t install|uninstall|\u043e\u0442\u043a\u0440\u044b\u0442\u044c|\u043e\u0442\u043c\u0435\u043d|\u043d\u0435 \u0443\u0441\u0442\u0430\u043d\u0430\u0432\u043b|\u0443\u0434\u0430\u043b\u0438\u0442\u044c|\u53d6\u6d88|\u6682\u4e0d\u5b89\u88c5|\ucde8\uc18c|\uc124\uce58 \uc548 \ud568)'
    foreach ($resourceId in $knownIds) {
        $node = Get-NodeByResourceId $Xml $resourceId
        $semanticText = if ($node) { Get-NodeSemanticText $node } else { '' }
        if ($node -and $node -match 'enabled="true"' -and
            $semanticText -match $positivePattern -and
            $semanticText -notmatch $negativePattern) {
            return $node
        }
    }

    foreach ($node in Get-UiNodes $Xml) {
        $semanticText = Get-NodeSemanticText $node
        if ($node -match 'class="[^\"]*Button"' -and
            $node -match 'clickable="true"' -and
            $node -match 'enabled="true"' -and
            $semanticText -match $positivePattern -and
            $semanticText -notmatch $negativePattern) {
            return $node
        }
    }
    return $null
}

function Test-IsPackageInstallerSurface {
    param([string]$Xml)

    if ($Xml -match 'resource-id="(?:com\.(?:android|google|vivo|bbk)\.)?[^\"]*packageinstaller[^\"]*:id/' -or
        $Xml -match 'package="[^\"]*(?:packageinstaller|permissioncontroller)[^\"]*"') {
        return $true
    }
    return $Xml -match 'resource-id="[^\"]*(?:deleted_file_state_cb|install_risk_checkbox|install_confirm_button|btn_continue)"'
}

function Get-CurrentStandardOutput {
    if (Test-Path -LiteralPath $stdoutPath) {
        return (Get-Content -LiteralPath $stdoutPath -Raw -ErrorAction SilentlyContinue)
    }
    return ''
}

function Invoke-TapNode {
    param([string]$Node)

    if (-not $Node -or $Node -notmatch 'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"') {
        return $false
    }
    $x = [int](([int]$matches[1] + [int]$matches[3]) / 2)
    $y = [int](([int]$matches[2] + [int]$matches[4]) / 2)
    Invoke-AdbDeviceAction -Action 'adb-installer-tap' `
        -Arguments @('shell', 'input', 'tap', "$x", "$y") | Out-Null
    return $true
}

if ($SharedFileInstall) {
    if ($NoStreaming) { throw 'SharedFileInstall and NoStreaming are mutually exclusive' }
    $expectedHash = (Get-FileHash -LiteralPath $resolvedApk -Algorithm SHA256).Hash.ToLowerInvariant()
    $sharedApk = "/sdcard/Download/lsx4-matrix-$expectedHash.apk"
    Invoke-AdbDeviceAction -Action 'adb-stage-local-installer-apk' -Arguments @('push', $resolvedApk, $sharedApk) | Write-Output
    $stagedDigest = ((Invoke-AdbDeviceAction -Action 'adb-verify-local-installer-apk' -Arguments @('shell','sha256sum',$sharedApk)) -join '').Split(' ')[0]
    if ($stagedDigest -cne $expectedHash) { throw 'Shared APK SHA-256 mismatch; no installer opened' }
    $launch = Invoke-AdbDeviceAction -Action 'adb-open-local-installer' -Arguments @('shell','am','start','-a','android.intent.action.VIEW','-d',"file://$sharedApk",'-t','application/vnd.android.package-archive')
    if (($launch -join ' ') -match 'Error:|Exception') { throw ($launch -join ' ') }
    $launch | Write-Output
    $localDeadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $localDeadline) {
        $paths = @(Invoke-AdbDeviceAction -Action 'adb-check-local-install-package' -Arguments @('shell','pm','path',$expectedPackage) -AllowFailure)
        if ($paths.Count -eq 1 -and $paths[0] -match '^package:(/data/app/[A-Za-z0-9_~./+=-]+\.apk)$') {
            $installedApk = $Matches[1]
            $digest = ((Invoke-AdbDeviceAction -Action 'adb-check-local-install-sha' -Arguments @('shell','sha256sum',$installedApk)) -join '').Split(' ')[0]
            if ($digest -ceq $expectedHash) {
                Write-Output 'Success'
                Write-Output "Installed APK SHA-256 verified: $digest"
                Write-Output 'Vivo package-installer confirmation completed automatically.'
                Invoke-AdbDeviceAction -Action 'adb-set-installer-attribution' -Arguments @('shell','pm','set-installer',$expectedPackage,$installerPackage) | Out-Null
                $state = (Invoke-AdbDeviceAction -Action 'adb-verify-installer-attribution' -Arguments @('shell','dumpsys','package',$expectedPackage)) -join "`n"
                if ($state -notmatch ('installerPackageName=' + [regex]::Escape($installerPackage))) { throw 'Installer attribution verification failed' }
                Write-Output "Vivo installer attribution verified: $installerPackage"
                return
            }
        }
        $dump = Invoke-AdbDeviceAction -Action 'adb-installer-ui-dump' -Arguments @('shell','uiautomator','dump','/sdcard/lsx4-install.xml') -AllowFailure
        if (($dump -join ' ') -notmatch 'dumped') { Start-Sleep -Milliseconds 500; continue }
        $xml = (Invoke-AdbDeviceAction -Action 'adb-installer-ui-read' -Arguments @('shell','cat','/sdcard/lsx4-install.xml')) -join ''
        if (Test-IsPackageInstallerSurface $xml) {
            if ($DiagnosticsDirectory) {
                $diagnosticSequence++
                $evidencePath = Join-Path $DiagnosticsDirectory ("installer-local-" + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + "-$diagnosticSequence.xml")
                $xml | Set-Content -LiteralPath $evidencePath -Encoding utf8
            }
            $failure = Get-NodeByResourceId $xml 'com.android.packageinstaller:id/tv_fail_reason'
            if ($failure) { throw ("Local installer failure: " + (Get-NodeSemanticText $failure)) }
            $node = Get-InstallerConsentNode $xml
            if (-not $node) { $node = Get-InstallerPositiveButtonNode $xml }
            if ($node) {
                Write-Output ("Local installer action: " + $node)
                Invoke-TapNode $node | Out-Null
            }
        }
        Start-Sleep -Milliseconds 500
    }
    throw 'Local installer timed out; installed APK did not match requested SHA-256. Shared APK retained.'
}

$install = $null
try {
    Assert-AgentChatDeviceLease -Action 'adb-install-apk'
    $installArguments = @('-s', "`"$adbTarget`"", 'install', '-r')
    if ($NoStreaming) { $installArguments += '--no-streaming' }
    $installArguments += "`"$resolvedApk`""
    $install = Start-Process -FilePath $adb `
        -ArgumentList $installArguments `
        -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    $adbReportedSuccess = $false
    $checkboxTapped = $false
    $positiveButtonTapped = $false
    while ([DateTime]::UtcNow -lt $deadline) {
        $install.Refresh()
        $stdoutSnapshot = Get-CurrentStandardOutput
        if ($stdoutSnapshot -match '(?m)^\s*Success\s*$') {
            $adbReportedSuccess = $true
            break
        }
        if ($install.HasExited) {
            break
        }

        $dumpResult = Invoke-AdbDeviceAction -Action 'adb-installer-ui-dump' `
            -Arguments @('shell', 'uiautomator', 'dump', '/sdcard/lsx4-install.xml') `
            -AllowFailure
        if (($dumpResult -join ' ') -notmatch 'dumped') {
            Start-Sleep -Milliseconds 500
            continue
        }
        $xml = ((Invoke-AdbDeviceAction -Action 'adb-installer-ui-read' `
            -Arguments @('shell', 'cat', '/sdcard/lsx4-install.xml') `
            -AllowFailure) -join '')
        if (Test-IsPackageInstallerSurface $xml) {
            if ($DiagnosticsDirectory) {
                $diagnosticSequence++
                $evidenceStem = Join-Path $DiagnosticsDirectory ("installer-" +
                    (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + "-$diagnosticSequence")
                $xml | Set-Content -LiteralPath "$evidenceStem.xml" -Encoding utf8
            }
            $checkbox = Get-InstallerConsentNode $xml
            if ($checkbox) {
                Write-Output ("Installer unchecked consent: " + $checkbox)
                if (Invoke-TapNode $checkbox) {
                    $checkboxTapped = $true
                    Start-Sleep -Milliseconds 350
                    continue
                }
            }

            $positiveButton = Get-InstallerPositiveButtonNode $xml
            if ($positiveButton) {
                Write-Output ("Installer positive action: " + $positiveButton)
                $positiveButtonTapped = Invoke-TapNode $positiveButton
                if ($positiveButtonTapped) {
                    Start-Sleep -Milliseconds 350
                    continue
                }
            }
        }
        Start-Sleep -Milliseconds 500
    }

    $install.Refresh()
    if (-not $adbReportedSuccess -and -not $install.HasExited) {
        throw "APK installation timed out after $TimeoutSeconds seconds"
    }
    if ($adbReportedSuccess) {
        if (-not $install.HasExited -and -not $install.WaitForExit(2000)) {
            Stop-Process -Id $install.Id -Force -ErrorAction SilentlyContinue
            $install.WaitForExit()
        }
    } else {
        $install.WaitForExit()
    }
    $stdout = if (Test-Path -LiteralPath $stdoutPath) {
        Get-Content -LiteralPath $stdoutPath -Raw
    } else { '' }
    $stderr = if (Test-Path -LiteralPath $stderrPath) {
        Get-Content -LiteralPath $stderrPath -Raw
    } else { '' }
    if ($stdout -match '(?m)^\s*Failure\b' -or
        (-not $adbReportedSuccess -and $install.ExitCode -ne 0)) {
        throw "adb install failed ($($install.ExitCode))`n$stdout`n$stderr"
    }
    if ($stdout -notmatch '(?m)^\s*Success\s*$') {
        throw "adb install ended without reporting Success`n$stdout`n$stderr"
    }
    Write-Output $stdout.Trim()
                                                                            
                                                                            
                                                                       
    $confirmationActions = @()
    if ($checkboxTapped) { $confirmationActions += 'checkbox' }
    if ($positiveButtonTapped) { $confirmationActions += 'continue/install' }
    if ($confirmationActions.Count -gt 0) {
        Write-Output ("Vivo package-installer actions: " +
            ($confirmationActions -join ', ') + '.')
    } else {
        Write-Output 'Vivo package-installer actions: OEM prompt was not required.'
    }
    Write-Output 'Vivo package-installer confirmation completed automatically.'

                                                                            
                                                                              
                                                                          
    Invoke-AdbDeviceAction -Action 'adb-set-installer-attribution' `
        -Arguments @('shell', 'pm', 'set-installer', $expectedPackage,
            $installerPackage) | Out-Null
    $packageState = ((Invoke-AdbDeviceAction `
        -Action 'adb-verify-installer-attribution' `
        -Arguments @('shell', 'dumpsys', 'package', $expectedPackage)) -join "`n")
    if ($packageState -notmatch
        ('installerPackageName=' + [regex]::Escape($installerPackage))) {
        throw "Vivo installer attribution verification failed for $expectedPackage"
    }
    Write-Output "Vivo installer attribution verified: $installerPackage"
} finally {
    if ($install) {
        $install.Refresh()
        if (-not $install.HasExited) {
            Stop-Process -Id $install.Id -Force -ErrorAction SilentlyContinue
        }
    }
    Remove-Item -LiteralPath $stdoutPath, $stderrPath -Force -ErrorAction SilentlyContinue
}
