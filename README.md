# deploy-ios-roamrun

Build an iOS app on a Mac and install it on one or more paired iPhones or iPads. `deploy-ios` uses Xcode for signing and the [RoamRun cellular handoff fork](#2-build-the-roamrun-fork-and-install-deploy-ios) for remote connections over Tailscale. It can queue a locked device, retry an offline device, or publish an eligible build for manual installation in Safari.

**Start with direct delivery.** The first-install example below disables over-the-air (OTA) publication and retries. The default deployment command can publish a build to your tailnet if a device is unreachable. Review [private OTA](#private-ota) before using that default.

**Phone disappeared when you switched Wi-Fi off?** Rejoin the Mac’s Wi-Fi and keep the iPhone unlocked. Open the [recovery and live handoff prompt](CELLULAR_HANDOFF.md) on the Mac running Xcode. You can prepare the tunnel on that same network.

## Set up another Mac

**Using Codex or Claude Code?** Copy the [complete setup prompt](SETUP_PROMPT.md) into a new session on the other Mac. For a manual install, follow the steps below. The two public repositories contain source code. Create signing credentials, device pairings and RoamRun mappings on this Mac. Leave the old Mac’s Keychain, profiles, device records, queues and logs in place.

### 1. Prepare Xcode and Tailscale

- Use an Apple silicon Mac with an administrator account, an APFS checkout and full Xcode 26 or newer with support for the device. RoamRun requires iOS or iPadOS 17.4 or newer. Install [rustup](https://rustup.rs/) if missing. The Makefile uses the toolchain pinned in `Rust/RoamRunDevice/rust-toolchain.toml`.
- Launch Xcode once. Install the iOS components, select Xcode under **Settings → Locations → Command Line Tools**, and sign in under **Settings → Accounts** or **Apple Accounts**. Choose your team in **Signing & Capabilities** for the app and each extension.
- Install [Tailscale](https://tailscale.com/download) on both the Mac and the device. Connect them to the same tailnet. The CLI expects the Mac app at `/Applications/Tailscale.app`.
- For OTA, enable [MagicDNS and HTTPS certificates](https://tailscale.com/docs/how-to/set-up-https-certificates) in the tailnet’s DNS settings. Restrict access to trusted devices. Choose a nonidentifying machine name before requesting a certificate because certificate names can appear in public transparency logs. Keep Funnel off.

### 2. Build the RoamRun fork and install deploy-ios

Use the **RoamRun fork** on `feature/cellular-handoff` for the same-Wi-Fi switch. The upstream Homebrew cask lacks this feature. Both apps use the same bundle ID and settings. Keep any existing stock app, quit it before opening the fork and run only one copy at a time.

These commands are for a fresh Mac. They resolve both public GitHub repositories by stable ID without requiring a GitHub login. Use a permanent checkout because the retry agent runs code from it every minute. If a folder or link already exists, check its owner and contents before proceeding. Run each block only after the previous block succeeds.

```sh
(
  set -eu
  xcodebuild -version
  xcrun --find devicectl
  rustup --version
  mkdir -p "$HOME/Developer"
  cd "$HOME/Developer"
  repo_url() {
    curl -q -fsS -A 'deploy-ios/1.0' "https://api.github.com/repositories/$1" |
      /usr/bin/plutil -extract clone_url raw -o - -
  }
  git clone --branch feature/cellular-handoff "$(repo_url 1503437736)" RoamRun
  git clone --branch main "$(repo_url 1503363846)" deploy-ios-roamrun
  git -C RoamRun log -1 --oneline
  git -C deploy-ios-roamrun log -1 --oneline
)
```

Review the source before building. The first tested handoff commit is `3f9be05152c1803e58e775f946532b9a76d2c335`, based on upstream v0.15.0. The fork reports the upstream version. Verify the branch, bundled helper and UI to identify it.

```sh
(
  set -eu
  cd "$HOME/Developer/RoamRun"
  test "$(git branch --show-current)" = feature/cellular-handoff
  app="$HOME/Applications/RoamRun Handoff.app"
  cli="$HOME/.local/bin/roamrun"
  for path in "$app" "$cli"; do
    if test -e "$path" || test -L "$path"; then
      echo "Already exists, check before continuing — $path"
      exit 1
    fi
  done
  /usr/bin/python3 -IB scripts/test-handoff.py
  make app SIGN_ID=-
  codesign --verify --deep --strict RoamRun.app
  cmp Resources/deploy-ios-bridge RoamRun.app/Contents/Resources/deploy-ios-bridge
  mkdir -p "$HOME/Applications" "$HOME/.local/bin"
  ditto RoamRun.app "$app"
  codesign --verify --deep --strict "$app"
  ln -s "$app/Contents/MacOS/RoamRun" "$cli"
  "$cli" version
)
```

The Python checks simulate filter changes. The helper ships inside the app. This is a locally signed Mac build. macOS may request permissions after a rebuild. The iOS app’s signing team is configured separately in Xcode.

Run the deployment installer as your login user without `sudo`. Put `~/.local/bin` first on PATH in your shell startup file, usually `~/.zshrc`. Skip RoamRun’s optional system-wide CLI installer.

```sh
export PATH="$HOME/.local/bin:$PATH"
(
  set -eu
  cd "$HOME/Developer/deploy-ios-roamrun"
  /usr/bin/python3 -IB tests/test_deploy.py
  /usr/bin/python3 -IB install.py
  deploy-ios --version
  command -v roamrun
)
```

The installer, retry worker, `deploy-ios setup` and OTA use the Handoff bundle when it contains an executable and helper. Existing stock installations can still use the Homebrew app and CLI. Check for **Selected app RoamRun Handoff.app** in the installer output and `deploy-ios doctor`.

| Installed item | Location |
| --- | --- |
| RoamRun CLI | `~/.local/bin/roamrun` → `~/Applications/RoamRun Handoff.app/Contents/MacOS/RoamRun` |
| Deployment CLI | `~/.local/bin/deploy-ios` → `pkg/deploy.py` |
| Claude Code skill | `~/.claude/skills/deploy-ios` → `pkg/skill` |
| Codex skill | `~/.codex/skills/deploy-ios` and `~/.agents/skills/deploy-ios` → `pkg/skill` |
| Retry agent | `~/Library/LaunchAgents/local.deploy-ios.retry.plist` |

If `CODEX_HOME` is set, the installer uses its `skills` directory in place of `~/.codex/skills`. Start a fresh Claude Code or Codex session and invoke `/deploy-ios` or `$deploy-ios` respectively. Specify the project, devices and whether publication is allowed.

### 3. Pair each device and start RoamRun

1. Connect the unlocked device to **this Mac** over USB. Accept Trust if prompted and confirm the device appears in Xcode. Enable **Settings → Privacy & Security → Developer Mode** on the device, restart and confirm. If the setting is missing, initiate pairing in Xcode first. See [Apple’s device setup](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device).
2. Run the app once from Xcode to check trust, development signing and provisioning. The app and its extensions need profiles that cover the intended devices.
3. Run `deploy-ios setup` and confirm that **RoamRun Handoff.app** opens. In the RoamRun menu bar app, choose **Open RoamRun → Add Device** while connected by USB or on the same Wi-Fi. Allow local network access if macOS asks.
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

### 5. Move from home Wi-Fi to cellular

For a guided test, copy the [cellular handoff prompt](CELLULAR_HANDOFF.md) into Codex or Claude Code. The setup prompt leaves live handoff off until you request it.

Keep the Mac awake, logged in and connected to Tailscale. This fork lets one iPhone at a time prepare a bridge on the Mac’s Wi-Fi. You can still deploy to multiple devices. No second Wi-Fi network or router changes are needed for handoff.

1. Unplug **USB only**. Leave the phone unlocked, with Wi-Fi and Tailscale on. Verify Xcode still sees it wirelessly. Finish any pending `deploy-ios` jobs. Enable **RoamRun → Settings → Network → Keep debugging on cellular**.
2. Select the phone in RoamRun. At **On this Wi-Fi**, use **Check connection**. After **Connection check passed**, turn on **Cellular handoff**. Approve the macOS administrator prompt locally. For up to ten minutes the Mac filters direct pairing and incoming Bonjour for this phone, which can temporarily affect local discovery.
3. After approval, look for **Preparing tunnel**. **Wait for Ready to switch in the Cellular handoff panel.** This confirms live tunnel traffic and a successful Xcode query. While the phone is on the Mac’s network, `ready=true` can also mean direct access. Turn off Wi-Fi on the phone only after the panel confirms the switch. Leave Tailscale and cellular data on.
4. Look for **Cellular active**, **Local filter → Released**, **Tunnel → Live**, and fresh **Xcode** checks beside the **Keepalive** timer. Run `deploy-ios status` and, if desired, repeat the direct install from step 4. The helper checks Xcode about every seven seconds for up to an hour, using mobile data and battery.
5. To test keepalive, watch fresh Xcode checks for at least **two minutes after filter release**. Confirm `roamrun status "Test Phone" --json` shows `state=ready`, `network=cellular` and `ready=true` for the selected phone. Choose **Stop Handoff**, rejoin Wi-Fi and verify local Xcode access. The temporary filter also rolls back automatically if handoff times out.

If the phone disappears, rejoin the Mac’s Wi-Fi, stop any interrupted handoff and verify rollback. If it disappears when you unplug USB while Wi-Fi is still on, check Xcode pairing, Local Network permission and the saved Tailscale peer before trying again. The [guided test](CELLULAR_HANDOFF.md) covers both cases.

If **Waiting for approval** persists after approval and the filter is already active, leave Wi-Fi on. Stop Handoff, verify rollback and [update the whole app](#update-or-troubleshoot). The updated panel reads progress independently of diagnostics. Use the Activity log for troubleshooting and the live panel for the switch signal.

**IPv4 pairing is supported.** If the older helper reports “Could not match the Tailscale peer to a live local pairing socket” even though Xcode sees the phone over IPv4, [update the fork and rebuild the app](#update-or-troubleshoot). The helper is bundled in the signed app. Pulling source alone leaves the old check installed. With the phone on the Mac’s Wi-Fi and the bridge started, check the selected profile without loading rules.

```sh
app="$HOME/Applications/RoamRun Handoff.app"
/usr/bin/python3 -IB "$app/Contents/Resources/deploy-ios-bridge" check "Test Phone" --bonjour
```

The IPv4 check verifies the phone’s Bonjour address, LAN interface, Tailscale peer, active Apple pairing connection and Xcode identity. Use **Check connection** on the phone’s RoamRun page to repeat the preflight from the app without an administrator prompt. It polls for a direct path for up to 15 seconds after waking the peer. If Terminal and the app disagree, check the **Cellular handoff** entries in **Activity log**. Keep Wi-Fi on until the live handoff panel confirms **Ready to switch**.

**On macOS 27**, [an app can see an empty IPv4 neighbor table](https://developer.apple.com/forums/thread/822025?page=2) even when Terminal sees the phone. Keep Local Network enabled. The updated fork automatically checks the selected phone through Bonjour, the current direct Tailscale endpoint and a paired Xcode network session. Wait for **Connection check passed**. An early log entry with zero IPv4 neighbors is only a sample. If the installed app still stops there, rebuild and replace the whole bundle from the updated fork.

A new bridge still needs Wi-Fi. If the session drops or the phone sleeps, rejoin Wi-Fi and reconnect. If the phone is already on **another Wi-Fi** with internet access, the ordinary bridge can start there. Wait for **Ready for Xcode** before switching to cellular. See `docs/cellular-handoff.md` in the RoamRun checkout for diagnostics.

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

RoamRun serves recent builds through [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) on HTTPS port `41443` by default. Keep the Mac awake and RoamRun open. For an ad hoc build, use a paid development team, register the intended devices and export **Release Testing** from Xcode Organizer. RoamRun also accepts Enterprise builds. A development-signed `.app` alone cannot be published by RoamRun. See [Apple’s distribution guide](https://developer.apple.com/documentation/xcode/distributing-apps-to-your-development-devices) and the [upstream RoamRun OTA guide](https://github.com/mh-mobile/RoamRun/blob/main/docs/ota.md).

### One bookmark for Wi-Fi and cellular

Choose a Mac to host the install page. In the updated fork, enable **Settings → Network → Keep the Tailscale install page available when empty**. Copy the full HTTPS address below the switch. In Safari on each phone, verify **No builds yet** before the first publication. Test the same bookmark over cellular with Tailscale on. No Xcode tunnel or firewall filter is needed for an OTA install.

When the phones use different tailnets, each phone needs access to the hosting Mac and its HTTPS port. [Tailscale sharing](https://tailscale.com/docs/features/sharing) is directional. Verify access from each phone. Publishing on a second Mac creates a separate page. To use one bookmark, publish both Macs’ signed IPAs on the selected host.

For each app, check that the distribution profile includes the intended phones and the signing Mac has its distribution identity. An Xcode archive with a development profile can still be exported. If export reports **No profiles**, create or refresh the app’s Ad Hoc profile with your team in Xcode Organizer. Renew expired certificates and profiles as needed.

Choose one of these workflows when you intend to publish.

```sh
# Publish an exported IPA for manual installation.
deploy-ios ./Client-AdHoc.ipa --device "Test Phone" --ota-only

# Check every saved target first. Only the second command publishes.
deploy-ios ./Client-AdHoc.ipa --all --ota-only --dry-run
deploy-ios ./Client-AdHoc.ipa --all --ota-only

# Try direct installation first, with a matching IPA available as fallback.
deploy-ios ./Build/Client.app --device "Test Phone" --ota-ipa ./Client-AdHoc.ipa

# Archive and export a project, allowing Xcode to update signing assets with Apple.
deploy-ios --scheme Client --device "Test Phone" --ota-only --provision
```

For manual signing use `--export-options PATH` with a local distribution export plist. A fallback IPA must match the team, bundle ID and build number. Open the reported URL in Safari, tap **Install**, then check the app on the device. Page verification confirms publication only. The empty-page preference defaults to off. Disable it and move stored builds out of the OTA folder to take the page down.

## Update or troubleshoot

Review incoming changes before updating either checkout. For the CLI, run the following on each Mac.

```sh
cd "$HOME/Developer/deploy-ios-roamrun" &&
  git pull --ff-only &&
  /usr/bin/python3 -IB tests/test_deploy.py &&
  deploy-ios doctor
```

CLI and worker changes take effect on their next run. Open a new chat for updated skills. Rerun `/usr/bin/python3 -IB install.py` from the deployment checkout if the installer or LaunchAgent configuration changes.

**Update the fork separately.** Finish installs and stop handoff before quitting RoamRun. From the RoamRun checkout, check that `git branch --show-current` is `feature/cellular-handoff`, then run `git pull --ff-only`, `/usr/bin/python3 -IB scripts/test-handoff.py` and `make app SIGN_ID=-`. Check the signature and helper as in step 2. Move the old Handoff app to a backup location and copy the new bundle to the same path. Leave the CLI link in place. Reopen with `deploy-ios setup`, verify the switch and run `deploy-ios doctor`. Upstream releases and Homebrew upgrades do not update this build.

**Refresh older agent instructions.** The `deploy-ios` links update with this checkout. The optional `roamrun` skill ships inside the Mac app. After rebuilding the fork, inspect `roamrun init --print`. If an existing RoamRun-managed skill still tells you to find another network, review edits and refresh it with `roamrun init --client codex` or `roamrun init --client claude`. Update symlinked skills at their source. Start a new chat.

- **Device unavailable** — Unlock the device, confirm Tailscale is connected at both ends, rejoin Wi-Fi and run `roamrun doctor "Test Phone"`.
- **Signing fails** — Check the selected team, enabled capabilities and profiles for each app and extension on this Mac.
- **Retry agent** — Pause with `launchctl bootout gui/$(id -u)/local.deploy-ios.retry`. Resume with `launchctl bootstrap gui/$(id -u) "$HOME/Library/LaunchAgents/local.deploy-ios.retry.plist"`.
- **Local state** — The queue, groups, DerivedData and retry logs live under `~/Library/Application Support/DeployIOS`. RoamRun keeps its own data under `~/Library/Application Support/RoamRun`. Keep both directories outside version control.
- **Remove OTA builds** — Quit RoamRun, move its `ota` folder out of its Application Support directory, reopen the app and check Tailscale Serve status.
