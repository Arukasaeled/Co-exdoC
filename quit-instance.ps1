using namespace System.Windows.Automation
param([int]$OwnerId, [long]$WindowHandle)

# Target the application's own Quit item. Never send keys to the foreground window.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$root = [AutomationElement]::FromHandle([IntPtr]$WindowHandle)
if ($root.Current.ProcessId -ne $OwnerId) { exit 2 }
$scope = [TreeScope]::Descendants
$barFilter = [PropertyCondition]::new([AutomationElement]::ControlTypeProperty,[ControlType]::MenuBar)
$itemFilter = [PropertyCondition]::new([AutomationElement]::ControlTypeProperty,[ControlType]::MenuItem)
$deadline = [DateTime]::UtcNow.AddSeconds(10)
do {
    # Chromium initially exposes only the native panes. Refresh the UIA root
    # until its renderer publishes the application menu.
    $root = [AutomationElement]::FromHandle([IntPtr]$WindowHandle)
    if ($root.Current.ProcessId -ne $OwnerId) { exit 2 }
    $bar = $root.FindFirst($scope,$barFilter)
    if ($bar) { $file = $bar.FindFirst($scope,$itemFilter) }
    if ($file) { break }
    Start-Sleep -Milliseconds 220
} while ([DateTime]::UtcNow -lt $deadline)
if (!$file -or $file.Current.ProcessId -ne $OwnerId) { exit 3 }
$menu = $file.GetCurrentPattern([ExpandCollapsePattern]::Pattern)
if ($menu.Current.ExpandCollapseState -ne [ExpandCollapseState]::Expanded) { $menu.Expand() }
$deadline = [DateTime]::UtcNow.AddSeconds(2)
do {
    Start-Sleep -Milliseconds 100
    foreach ($item in $root.FindAll($scope,$itemFilter)) {
        $info = $item.Current
        if ($info.ProcessId -ne $OwnerId -or !$info.IsEnabled) { continue }
        if ($info.Name -match '(^|\s)Ctrl\+Q$' -or $info.AcceleratorKey -eq 'Ctrl+Q') {
            $item.GetCurrentPattern([InvokePattern]::Pattern).Invoke()
            exit 0
        }
    }
} while ([DateTime]::UtcNow -lt $deadline)
exit 4
