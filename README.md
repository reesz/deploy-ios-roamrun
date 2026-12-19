# deploy-ios-roamrun

Build an iOS app on a Mac and install it on one or more paired iPhones or iPads. `deploy-ios` uses Xcode for signing and [RoamRun](https://github.com/mh-mobile/RoamRun) for remote connections over Tailscale. It can queue a locked device, retry an offline device, or publish an eligible build for manual installation in Safari.

**Start with direct delivery.** The first-install example below disables over-the-air (OTA) publication and retries. The default deployment command can publish a build to your tailnet if a device is unreachable. Review [private OTA](#private-ota) before using that default.

## Set up another Mac

Set up each Mac independently. Clone the source, then create signing credentials, device pairings and RoamRun mappings on the new Mac. Keep the old Mac’s Keychain, profiles, device records, queues and logs on that Mac.

### 1. Prepare Xcode and Tailscale

- Use an Apple silicon Mac with an administrator account, [Homebrew](https://brew.sh/) under `/opt/homebrew`, and the full Xcode app. [RoamRun requirements](https://github.com/mh-mobile/RoamRun/blob/main/docs/install.md) include macOS 13 or later, iOS or iPadOS 17.4 or later and an Xcode version that supports your device.
- Launch Xcode once. Install the iOS components, select Xcode under **Settings → Locations → Command Line Tools**, and sign in under **Settings → Accounts** or **Apple Accounts**. Choose your team in **Signing & Capabilities** for the app and each extension.
- Install [Tailscale](https://tailscale.com/download) on both the Mac and the device. Connect them to the same tailnet. The CLI expects the Mac app at `/Applications/Tailscale.app`.
- For OTA, enable [MagicDNS and HTTPS certificates](https://tailscale.com/docs/how-to/set-up-https-certificates) in the tailnet’s DNS settings. Restrict access to trusted devices. Choose a nonidentifying machine name before requesting a certificate because certificate names can appear in public transparency logs. Keep Funnel off.

### 2. Install RoamRun and the command

Run these checks as the logged-in user in Terminal. Use the Homebrew cask so the app and the `roamrun` executable are both installed.

```sh
xcodebuild -version
xcrun --find devicectl
brew install --cask mh-mobile/tap/roamrun
/opt/homebrew/bin/roamrun version
```

On this repository’s GitHub page, copy the HTTPS URL under **Code**. Replace `REPOSITORY_URL` below with that URL. Pick a permanent, trusted checkout location because the retry agent runs code from it every minute.

```sh
mkdir -p "$HOME/Developer"
git clone REPOSITORY_URL "$HOME/Developer/deploy-ios-roamrun"
cd "$HOME/Developer/deploy-ios-roamrun"
/usr/bin/python3 -IB tests/test_deploy.py
/usr/bin/python3 -IB install.py
```

Run the installer without `sudo`. It links the CLI and skills to this checkout and loads a per-user LaunchAgent. If your shell cannot find `deploy-ios`, run the following line and add it once to your shell startup file, usually `~/.zshrc`.

```sh
export PATH="$HOME/.local/bin:$PATH"
```

| Installed item | Location |
| --- | --- |
| CLI | `~/.local/bin/deploy-ios` → `pkg/deploy.py` |
| Claude Code skill | `~/.claude/skills/deploy-ios` → `pkg/skill` |
| Codex skill | `~/.codex/skills/deploy-ios` and `~/.agents/skills/deploy-ios` → `pkg/skill` |
| Retry agent | `~/Library/LaunchAgents/local.deploy-ios.retry.plist` |

If `CODEX_HOME` is set, the installer uses its `skills` directory in place of `~/.codex/skills`. Start a fresh Claude Code or Codex session and invoke `/deploy-ios` or `$deploy-ios` respectively. Specify the project, devices and whether publication is allowed.

### 3. Pair each device and start RoamRun

1. Connect the unlocked device to **this Mac** over USB. Accept Trust if prompted and confirm the device appears in Xcode. Enable **Settings → Privacy & Security → Developer Mode** on the device, restart and confirm. If the setting is missing, initiate pairing in Xcode first. See [Apple’s device setup](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device).
2. Run the app once from Xcode to check trust, development signing and provisioning. The app and its extensions need profiles that cover the intended devices.
3. Run `deploy-ios setup`. In the RoamRun menu bar app, choose **Open RoamRun → Add Device** while connected by USB or on the same Wi-Fi. Allow local network access if macOS asks.
4. Match the paired device to its own Tailscale peer. Give it a unique name, such as `Test Phone`, and choose **Start Bridge**. Repeat for each device. If a device already works in Xcode on this Mac, you can start at step 3.

```sh
deploy-ios devices
deploy-ios status
deploy-ios doctor
roamrun doctor "Test Phone"
```

Expect a saved device with a known UDID and a loaded retry agent. `deploy-ios doctor` also checks private HTTPS. An unused OTA port is normal before the first publication. A missing ad hoc profile affects OTA distribution. You can still use a development profile for direct installation.

### 4. Test a direct install

In the **app project directory**, replace the example scheme and device name. Run the project's usual dependency setup first. Keep the device unlocked.

```sh
deploy-ios --scheme Client --device "Test Phone" --dry-run
deploy-ios --scheme Client --device "Test Phone" --build-only
deploy-ios --scheme Client --device "Test Phone" --no-ota --no-queue --launch
```

The first command selects a destination and project. The second compiles and checks signing. Only the third installs and launches the app. A successful direct install needs no Safari step.

### 5. Test remote Wi-Fi and cellular

Keep the Mac awake, logged in and connected to Tailscale. Unplug the device and join a different Wi-Fi network with internet access, such as another phone’s hotspot. Check the bridge in RoamRun.

| RoamRun state | What it means |
| --- | --- |
| **On this Wi-Fi** | Xcode reaches the device over the local network. Going straight to cellular from here ends the session. |
| **Ready for Xcode** | The bridge is active. Try the direct install again before switching to cellular. |

To keep an active bridge on cellular, enable **RoamRun → Settings → Network → Keep debugging on cellular**. This uses mobile data. A fresh bridge needs Wi-Fi. If the session drops after sleep, a restart or a network change, rejoin Wi-Fi and reconnect. See [RoamRun’s cellular guide](https://github.com/mh-mobile/RoamRun/blob/main/docs/away.md).

## Projects, devices and groups

By default the CLI looks in the current directory and then its `ios` subdirectory, preferring a workspace. The default configuration is Debug. Select a project or workspace explicitly if several exist. For schemes with multiple app targets, add `--target`. Use `--xcconfig`, `--team` or repeated `--setting KEY=VALUE` options when needed. Build scripts run with your account’s permissions.

```sh
deploy-ios --workspace Client.xcworkspace --scheme Client --device "Test Phone" --no-ota
deploy-ios --project Client.xcodeproj --scheme Client --device "Test Phone" --device "Test Tablet" --no-ota
deploy-ios group qa "Test Phone" "Test Tablet"
deploy-ios groups
deploy-ios --group qa --scheme Client --no-ota
deploy-ios --all --build-only
```

Groups store RoamRun device IDs on this Mac. Recreate them after pairing on a new Mac and use `deploy-ios ungroup qa` to remove the example group. `--all` selects every saved RoamRun device. You can also supply a signed device build or an Xcode archive.

```sh
deploy-ios ./Build/Client.app --device "Test Phone" --no-ota
deploy-ios ./Client.xcarchive --group qa --no-ota
```

## Delivery and retries

| Situation | Default action |
| --- | --- |
| Ready and unlocked | Install directly. Add `--launch` to open the app. |
| Locked | Queue the signed build and retry after unlock. |
| Unreachable | Attempt private OTA. If that fails, queue the direct install. |
| Transfer result unclear | Stop and check the device before another attempt. |

Use `--no-ota` to prevent publication and `--no-queue` to prevent later attempts. The worker checks once per minute and backs off to hourly retries. A job expires after 24 hours or stops after 30 retries. A newer delivery supersedes a waiting one for the same bundle and destination. Successful OTA publication stops automatic installs for the covered devices.

```sh
deploy-ios queue
deploy-ios retry
deploy-ios cancel JOB
```

`retry` attempts all waiting jobs. Replace `JOB` with the ID from `queue` to cancel one. For deployments, exit code 0 means success, 1 indicates a failure, and 2 means queued or awaiting manual installation. Argument errors also use 2. Review individual results for partial failures or an app that installed but failed to launch.

## Private OTA

**Anyone who can reach the install page can download the IPA and its embedded signing data.** Selecting a device checks provisioning coverage. It does not restrict page access to that device. Review your tailnet access rules first. The CLI refuses publication when it detects Funnel.

RoamRun serves recent builds through [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) on HTTPS port `41443` by default. Keep the Mac awake and RoamRun open. For an ad hoc build, use a paid development team, register the intended devices and export **Release Testing** from Xcode Organizer. RoamRun also accepts Enterprise builds. A development-signed `.app` alone cannot be published by RoamRun. See [Apple’s distribution guide](https://developer.apple.com/documentation/xcode/distributing-apps-to-your-development-devices) and [RoamRun’s OTA guide](https://github.com/mh-mobile/RoamRun/blob/main/docs/ota.md).

Choose one of these workflows when you intend to publish.

```sh
# Publish an exported IPA for manual installation.
deploy-ios ./Client-AdHoc.ipa --device "Test Phone" --ota-only

# Try direct installation first, with a matching IPA available as fallback.
deploy-ios ./Build/Client.app --device "Test Phone" --ota-ipa ./Client-AdHoc.ipa

# Archive and export a project, allowing Xcode to update signing assets with Apple.
deploy-ios --scheme Client --device "Test Phone" --ota-only --provision
```

For manual signing use `--export-options PATH` with a local distribution export plist. A fallback IPA must match the team, bundle ID and build number. Open the reported URL in Safari, tap **Install**, then check the app on the device. Page verification confirms publication only.

## Update or troubleshoot

Review incoming changes before updating the trusted checkout. On each Mac, run the following from the clone.

```sh
git pull --ff-only
/usr/bin/python3 -IB tests/test_deploy.py
deploy-ios doctor
```

CLI and worker changes take effect on their next run. Open a new chat for updated skills. Rerun `/usr/bin/python3 -IB install.py` if the installer or LaunchAgent configuration changes.

- **Device unavailable** — Unlock the device, confirm Tailscale is connected at both ends, rejoin Wi-Fi and run `roamrun doctor "Test Phone"`.
- **Signing fails** — Check the selected team, enabled capabilities and profiles for each app and extension on this Mac.
- **Retry agent** — Pause with `launchctl bootout gui/$(id -u)/local.deploy-ios.retry`. Resume with `launchctl bootstrap gui/$(id -u) "$HOME/Library/LaunchAgents/local.deploy-ios.retry.plist"`.
- **Local state** — The queue, groups, DerivedData and retry logs live under `~/Library/Application Support/DeployIOS`. RoamRun keeps its own data under `~/Library/Application Support/RoamRun`. Keep both directories outside version control.
- **Remove OTA builds** — Quit RoamRun, move its `ota` folder out of its Application Support directory, reopen the app and check Tailscale Serve status.
