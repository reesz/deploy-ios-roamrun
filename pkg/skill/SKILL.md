---
name: deploy-ios
description: Build and deploy ordinary Xcode iOS projects to named physical iPhones or iPads on this Mac with the global deploy-ios CLI and RoamRun over Tailscale. Use for multi-device installs, retry queues, private OTA fallback, and remote device readiness. Exclude simulator-only work and App Store or TestFlight releases.
---

# Deploy an iOS build

Use the installed `deploy-ios` command, normally at `~/.local/bin/deploy-ios`. It accepts a project directory, an Xcode project or workspace, a signed device app, an archive or an IPA.

## Choose destinations

- Run `deploy-ios devices` and `deploy-ios status`. Read `deploy-ios groups` if a group was requested. In a sandbox, use normal host access for CoreDevice, Xcode signing, the queue, or Tailscale. A sandbox error alone does not establish that the phone is offline.
- Respect the requested project, scheme, configuration and devices. Resolve a named destination to its saved RoamRun name. Use `--device` repeatedly for multiple devices. Use `--group NAME` or `--all` only if that set was requested. If the intended targets are unclear, clarify before installing.
- Check the selected app in `deploy-ios doctor`. A new phone needs Developer Mode, Xcode trust and an individual RoamRun mapping. `deploy-ios setup` opens the chosen app. Pair nearby, add the corresponding Tailscale peer and start its bridge.

## Moving to cellular

- Start on Wi-Fi with Tailscale active and **Settings → Network → Keep debugging on cellular** enabled. On a different Wi-Fi wait for **Ready for Xcode**. A lost session needs Wi-Fi again.
- On the Mac's Wi-Fi use **RoamRun Handoff.app** from the fork. Explain the temporary Mac filter, admin prompt and mobile data cost before starting a handoff. Handle one iPhone at a time. Unplug USB and keep the phone unlocked. From **On this Wi-Fi**, enable **Cellular handoff** for the selected phone. Let the user handle macOS authorization.
- Only at **Ready to switch** tell the user to disable Wi-Fi on that phone. Confirm **Cellular active**, **Local filter → Released**, and fresh Xcode checks. The filter expires within ten minutes. Keepalive can run for up to an hour. Use **Stop Handoff** and rejoin Wi-Fi to restore local access.

## Build and deliver

Use `deploy-ios --help` for flags. Examples use placeholders for the device and project.

```sh
deploy-ios --workspace App.xcworkspace --scheme App --device "Phone" --dry-run
deploy-ios --project App.xcodeproj --scheme App --device "Phone" --build-only
deploy-ios --scheme App --device "Phone" --device "Tablet" --no-ota --launch
deploy-ios ./Build/App.app --device "Phone" --no-ota
deploy-ios ./App.xcarchive --group testers --ota-only
```

- A dry run selects targets and checks an existing artifact. Build-only compiles and checks signing locally. For ambiguous workspaces, specify the project or workspace, scheme and, if needed, `--target`. The default configuration is Debug. Keep the project's normal setup for generated workspaces, custom build scripts or flavors. Pass their signed output to the CLI.
- A direct install may also queue a retry for the same device. Use `--no-queue` for a one-time attempt. Add `--launch` when requested. Preserve existing app data. Never uninstall as a workaround.
- By default a disconnected device can trigger private OTA publication. Anyone with access to the page on this tailnet can download the IPA, which embeds signing and provisioning data. Use `--no-ota` if publication is outside the request or the current session’s permissions. If identity protection permits only a specific local install to an owned, paired device, use `--no-ota` for that explicit device and do not send signing or device data elsewhere. Never use public Funnel.
- OTA needs a matching Release Testing (ad hoc) or Enterprise IPA. The CLI can archive a project and export locally. Supply `--ota-ipa PATH` for a prebuilt development app or `--export-options PATH` for manual distribution signing. Use `--provision` only if communicating with Apple and updating signing assets is authorized and permitted. Keep certificates, device IDs and install URLs out of public logs.
- Report each target as installed, queued, awaiting Safari installation, failed, or unconfirmed. Exit 0 means the command succeeded, 2 means manual or pending delivery for a deployment, and 1 means a failure. Check the output for partial results and launch failures. An OTA page alone cannot confirm installation.

## Retry safely

`deploy-ios queue` shows pending jobs. `deploy-ios retry` retries all waiting jobs, so first check the scope. `deploy-ios cancel JOB` removes that queued snapshot. The user LaunchAgent retries with backoff for up to 24 hours while the Mac is awake and logged in. Superseding a build removes only matching app and destination jobs. Successful OTA publication stops queued installs for those destinations. If an install timed out after starting, check the device before another attempt. The worker does not repeat an ambiguous transfer.
