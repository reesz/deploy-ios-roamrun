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

1. Use only the requested iPhone. Never substitute a different phone that passes preflight.
Check the running application and CLI paths. Use ~/Applications/RoamRun Handoff.app
and the feature/cellular-handoff fork. The upstream app has the same version and bundle ID.
If there is a healthy cellular session, preserve it and report its status. Avoid interrupting
active bridges, handoffs or deployments.

In the fork checkout (normally ~/Developer/RoamRun), verify the remote and branch.
Review incoming changes and fast-forward a clean checkout with git pull --ff-only if needed.
Verify that this build includes the macOS 27 Bonjour check and independent progress readers.
Stop if the following command fails.
git merge-base --is-ancestor d6494e9d6df215d24434c867a19a285160781d67 HEAD

Preserve local changes. Read docs/cellular-handoff.md.
Compare Resources/deploy-ios-bridge to the installed app's Contents/Resources/deploy-ios-bridge.
An older helper can stop at zero IPv4 neighbors even when the Terminal check succeeds.

If the helper is outdated or the running build cannot be verified, run /usr/bin/python3 -IB scripts/test-handoff.py and
make app SIGN_ID=- from the updated fork. Verify codesign --verify --deep --strict RoamRun.app
and cmp Resources/deploy-ios-bridge RoamRun.app/Contents/Resources/deploy-ios-bridge.
When idle, quit the old app, back it up and use ditto to install the full verified bundle at
the same path. Preserve settings, profiles and symlinks. Verify the installed signature and
helper again. Open the correct app and confirm its running path. Do not edit the signed app
in place, reinstall the stock cask or use a standalone helper from PATH.

2. Identify the intended iPhone. Check Tailscale on both devices, this Mac's Xcode pairing,
the saved iPhone-to-peer mapping, Developer Mode, Local Network permission and deployment queue.
Use deploy-ios devices, deploy-ios status, deploy-ios queue, roamrun status "<name>" --json and
roamrun doctor "<name>" with the saved name. Keep identifiers private.
If a prior attempt is stuck, help me stop it and confirm rollback before retrying.
Avoid changes to other devices, pairings, pending jobs, the router or tailnet. Do not deploy.

3. When the phone is visible, tell me to unplug USB ONLY and leave Wi-Fi on. Confirm the
phone remains reachable wirelessly. If it disappears now, keep Wi-Fi on and diagnose local
discovery and pairing. Enable Settings → Network → Keep debugging on cellular in RoamRun.
Start the selected phone's bridge if needed. Wait for On this Wi-Fi. If the switch is missing
or disabled, identify the exact cause before proceeding.

Run this preflight as the logged-in user, replacing <name> with the saved device name.
/usr/bin/python3 -IB "$HOME/Applications/RoamRun Handoff.app/Contents/Resources/deploy-ios-bridge" check "<name>" --bonjour

It checks the pairing path without loading any rules. The app can use a different check
than Terminal on macOS 27, even with Local Network access granted.
Open the phone's Activity log. Use Check connection in the running app and wait for its
result. This read-only check runs in the app environment. Direct path discovery polls for
up to 15 seconds after waking the peer. Keep Wi-Fi on even after Connection check passed.
If the app sees zero IPv4 neighbors, wait for the targeted Bonjour check. Look for
"Verified the selected phone through Bonjour and Xcode" and then "Connection check passed".
A first sample with "no match" is not a failure. The two paths may see different counts.
If either final check fails, stop before activation. Report only the Cellular handoff
lines with the endpoint category, neighbor counts, match result and error type. Avoid raw logs,
addresses and identifiers. Diagnose the specific failed check. Do not bypass it.
If the current endpoint is missing, a shell check with --recent-route may still use the
normal path on a later run. A pass alone does not prove that recent-route lookup worked.
If the app offers Check recent route and retry, use it only on the same trusted Wi-Fi after
the corresponding read-only check with --recent-route succeeds and I approve activation.

4. Explain the temporary Mac filter for this phone's direct pairing and Bonjour traffic,
the ten-minute rollback limit and up to an hour of mobile data and battery use for keepalive.
Confirm my approval before activation. With no pending deployments, use Cellular handoff
on the selected iPhone's detail page. Let me handle the macOS administrator prompt.
Watch for Preparing tunnel and the phase changes in Activity log. If Waiting for approval
persists after I approve, check the bundled helper status from step 6 with Wi-Fi still on.
If the filter is active but the panel stays frozen, choose Stop Handoff, verify rollback and
report the last Cellular handoff phase. Do not start a second filter.

5. Keep Wi-Fi on until the Cellular handoff panel actually shows Ready to switch with a
live tunnel and a fresh Xcode check. A connected VPN, On this Wi-Fi, Ready for Xcode or
ready=true alone is insufficient for this test. If you cannot see the panel, ask me to
confirm its exact state. Only then tell me to turn Wi-Fi off on the iPhone. Keep Tailscale
and cellular data on. Wait for my confirmation.

If authorization fails, keep Wi-Fi on, verify rollback and report the exact numeric code
from the live switch. Do not change entitlements or disable privacy controls.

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
