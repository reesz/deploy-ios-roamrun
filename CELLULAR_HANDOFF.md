# Recover an iPhone and test cellular handoff

For an existing [RoamRun Handoff setup](README.md#set-up-another-mac), paste the block below into Codex or Claude Code on the Mac running Xcode. If the phone disappeared after Wi-Fi was switched off, **rejoin the Mac’s Wi-Fi first**. Keep the phone unlocked and Tailscale on.

With the updated checkout in the default location, this one line also works.

```text
Read ~/Developer/deploy-ios-roamrun/CELLULAR_HANDOFF.md and guide me through its live test, pausing for my approval before activating the temporary filter.
```

## Full prompt

```text
Help me recover my iPhone and test Cellular handoff on this Mac using the RoamRun fork.
Stay on the Mac's existing Wi-Fi. We do not need a second Wi-Fi network or hotspot.
If I already turned off Wi-Fi and the phone disappeared, start by having me rejoin that same
network, unlock the phone and keep its screen awake. Give me one device action at a time.

1. Check the running application and CLI paths. Use ~/Applications/RoamRun Handoff.app
and the feature/cellular-handoff fork. The upstream app has the same version and bundle ID.
Check the installed Contents/Resources/deploy-ios-bridge helper and read the fork's
docs/cellular-handoff.md. If an old agent skill suggests changing networks, verify the fork's
actual UI and behavior. Do not replace the fork with the upstream cask.

2. Identify the intended iPhone. Check Tailscale on both devices, this Mac's Xcode pairing,
the saved iPhone-to-peer mapping, Developer Mode, Local Network permission and deployment queue.
Use deploy-ios devices, deploy-ios status, deploy-ios queue, roamrun status "<name>" --json and
roamrun doctor "<name>" with the saved name. Keep identifiers private. Check the current
handoff state before restarting anything. If a cellular session is healthy, preserve it
and report its status instead of restarting the test.
If a prior attempt is stuck, help me stop it and confirm rollback before retrying.
Avoid changes to other devices, pairings, pending jobs, the router or tailnet. Do not deploy.

3. When the phone is visible, tell me to unplug USB ONLY and leave Wi-Fi on. Confirm the
phone remains reachable wirelessly. If it disappears now, keep Wi-Fi on and diagnose local
discovery and pairing. Enable Settings → Network → Keep debugging on cellular in RoamRun.
Start the selected phone's bridge if needed. Wait for On this Wi-Fi. If the switch is missing
or disabled, identify the exact cause before proceeding.

4. Explain the temporary Mac filter for this phone's direct pairing and Bonjour traffic,
the ten-minute rollback limit and up to an hour of mobile data and battery use for keepalive.
Confirm my approval before activation. With no pending deployments, use Cellular handoff
on the selected iPhone's detail page. Let me handle the macOS administrator prompt.

5. Keep Wi-Fi on until the Cellular handoff panel actually shows Ready to switch with a
live tunnel and a fresh Xcode check. A connected VPN, On this Wi-Fi, Ready for Xcode or
ready=true alone is insufficient for this test. If you cannot see the panel, ask me to
confirm its exact state. Only then tell me to turn Wi-Fi off on the iPhone. Keep Tailscale
and cellular data on. Wait for my confirmation.

6. Verify Cellular active, Local filter Released, Tunnel Live and the Keepalive timer.
Confirm filter removal with this read-only command as the logged-in user.
/usr/bin/python3 -IB "$HOME/Applications/RoamRun Handoff.app/Contents/Resources/deploy-ios-bridge" status
Monitor for at least two minutes AFTER release. Verify repeated fresh Xcode checks and
roamrun status with state=ready, network=cellular and ready=true. Use a read-only
xcrun devicectl device info details query for the selected phone to confirm Xcode access.
Report any interruption. Never infer success from the VPN indicator alone.

7. After the test, choose Stop Handoff, help me rejoin the Mac's Wi-Fi and verify that
the temporary filter and keepalive are off and direct Xcode access is restored. If a
step fails, help me return to that safe state. Report the first failing step and the
specific error without exposing personal identifiers.
```

For manual steps, see [Move from home Wi-Fi to cellular](README.md#5-move-from-home-wi-fi-to-cellular). For a clean installation, use the [setup prompt](SETUP_PROMPT.md).
