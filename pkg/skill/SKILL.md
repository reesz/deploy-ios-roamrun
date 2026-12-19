---
name: deploy-ios
description: Use when building or deploying Xcode iOS projects to physical iPhones or iPads with deploy-ios and RoamRun over Tailscale, including same-Wi-Fi cellular handoff, devices disappearing after Wi-Fi is turned off, multi-device installs, retry queues, private OTA fallback and remote device readiness. Exclude simulator-only work and App Store or TestFlight releases.
---

# Deploy an iOS build

Use the installed `deploy-ios` command, normally at `~/.local/bin/deploy-ios`. It accepts a project directory, an Xcode project or workspace, a signed device app, an archive or an IPA.

## Private OTA from the building Mac

For an install page or a standalone OTA request, use `./ota` from the deployment checkout on the Mac doing the build, or `deploy-ios ota` with the updated global CLI. Each Mac hosts its own page. This route needs Tailscale HTTPS and distribution signing for publication. Skip RoamRun setup, device tunnels and SSH for this route.

- Check `./ota doctor` and `./ota status`. Run `./ota` to start the private page when requested. Restarting shares the stored unexpired builds for that address again. Keep the URL private.
- Check an exported IPA with `./ota ./App.ipa --dry-run`. For named device coverage use the paired inventory and `deploy-ios ./App.ipa --device "Phone" --ota-only --dry-run`.
- Only if publication is requested and permitted, run `./ota ./App.ipa`, `./ota ./App.xcarchive` or `./ota ./App.xcworkspace --scheme App`. The command starts the page automatically. Report the printed Safari link and that installation still requires confirmation. `./ota stop` takes the page offline and keeps builds.

## Choose destinations

- Run `deploy-ios devices` and `deploy-ios status`. Read `deploy-ios groups` if a group was requested. In a sandbox, use normal host access for CoreDevice, Xcode signing, the queue, or Tailscale. A sandbox error alone does not establish that the phone is offline.
- Respect the requested project, scheme, configuration and devices. Resolve a named destination to its saved RoamRun name. Use `--device` repeatedly for multiple devices. Use `--group NAME` or `--all` only if that set was requested. If the intended targets are unclear, clarify before installing.
- Check the selected app in `deploy-ios doctor`. A new phone needs Developer Mode, Xcode trust and an individual RoamRun mapping. `deploy-ios setup` opens the chosen app. Pair nearby, add the corresponding Tailscale peer and start its bridge.

## Moving to cellular

**Use the Mac's existing Wi-Fi.** The RoamRun fork can prepare a Tailscale iPhone on that network. Older skills may suggest a second network. Check the running Handoff app and use `CELLULAR_HANDOFF.md` at the deployment checkout root for a guided live test.

- If the phone disappeared, rejoin that same Wi-Fi and keep it awake. Check Tailscale on both devices, Xcode pairing and the saved peer. Stop an interrupted handoff and verify rollback. Unplug **USB only**, keep Wi-Fi on and confirm wireless access. A lost bridge needs Wi-Fi to start again.
- For a requested test, explain the temporary pairing and Bonjour filter (up to ten minutes), admin prompt and mobile data use (keepalive up to one hour). Confirm approval. With no pending jobs, enable **Settings → Network → Keep debugging on cellular** and start the bridge. At **On this Wi-Fi**, enable **Cellular handoff** for one iPhone. The user approves the macOS prompt.
- Keep Wi-Fi on until the panel shows **Ready to switch**. Confirm visually or ask the user to confirm the exact state. `ready=true` alone can mean direct access. Only then ask them to turn off Wi-Fi on the phone.
- Confirm **Cellular active**, **Local filter → Released** and **Tunnel → Live**. Monitor fresh Xcode checks for **at least two minutes after release**. Verify `roamrun status "Test Phone" --json` with the saved name shows `state=ready`, `network=cellular` and `ready=true`. Confirm with `xcrun devicectl device info details --device "$UDID"` using the selected phone's saved UDID. End the test with **Stop Handoff**, rejoin Wi-Fi and verify direct access and cleanup.
- If already bridged on a different Wi-Fi, the ordinary **Ready for Xcode** path also supports moving to cellular with **Keep debugging on cellular** enabled.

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
