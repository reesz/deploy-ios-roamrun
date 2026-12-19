# Set up another Mac

## Private OTA on the Mac building the app

Copy this block for OTA alone. It works with a fresh clone or an existing deployment checkout.

```text
Set up private OTA on this Mac using the current deploy-ios-roamrun main branch. Use the existing
checkout if available. Otherwise resolve the public repository URL with
curl -q -fsS -A 'deploy-ios/1.0' https://api.github.com/repositories/1503363846 | /usr/bin/plutil -extract clone_url raw -o - -
and clone it under ~/Developer. Verify the origin and branch, preserve local edits and only
fast-forward a clean checkout after reviewing changes.

Read README.md, ota, pkg/ota.py and pkg/ota.html. Run /usr/bin/python3 -IB tests/test_ota.py,
then ./ota doctor. Check Xcode, Tailscale, MagicDNS and HTTPS on THIS Mac. Explain any missing
prerequisite. Leave account and DNS changes to me. If the page would expose existing private
builds, confirm with me before restarting it. Otherwise run ./ota, verify ./ota status and give
me this Mac's HTTPS link to open in Safari on each phone. Keep personal details out of Git.

The building Mac hosts its own page. Skip RoamRun, SSH, pairing, handoff and firewall setup.
Never enable Funnel. Check signing locally. Do not publish a build, install on a phone or
change signing assets during setup. Show the one command for my IPA, archive or Xcode project.
```

## Direct Xcode installs, global CLI and retries

Copy the entire block into Codex or Claude Code on the target Mac. It covers a fresh install and checks existing installations before reuse. Physical device tests are optional.

Already installed? Use the [recovery and live cellular handoff prompt](CELLULAR_HANDOFF.md) if the phone disappeared or an agent suggested a second network.

```text
Set up this Mac for direct deployment of ordinary Xcode iOS projects to one or more paired devices
over Tailscale. Install the RoamRun fork with the Cellular handoff UI, the global deploy-ios
command, its shared Claude Code and Codex skill, and its per-user retry agent. Work through the
setup and verify it locally. Keep this independent of any particular Xcode project.

Use the logged-in user. Keep existing projects, unrelated files, signing identities, pairings, app
data, CLI links and queued work intact. Never copy secrets, provisioning profiles, logs, device
records or queues from another Mac. Keep personal identifiers, device IDs and tailnet details out of
shared output. Let me handle sign-ins, administrator prompts, USB trust and device-side actions.
Continue independent checks while waiting for me.

1. Check Apple silicon, full Xcode 26 or newer with iOS support, xcodebuild -version, xcrun --find
devicectl, /usr/bin/python3, Git, make, rustup and /Applications/Tailscale.app. Help me complete any
missing prerequisites, using https://rustup.rs/ for rustup. Use a permanent local APFS location
under ~/Developer. Check existing installs and running RoamRun copies before making changes.

2. Resolve the two public GitHub repositories with this shell function. No GitHub login is needed.

repo_url() {
  curl -q -fsS -A 'deploy-ios/1.0' "https://api.github.com/repositories/$1" |
    /usr/bin/plutil -extract clone_url raw -o - -
}

Use these commands for missing checkouts. For existing directories verify their remotes, branch and
working tree first. Preserve local changes. Only fast-forward a clean, matching checkout after
reviewing incoming changes.

mkdir -p "$HOME/Developer"
cd "$HOME/Developer"
git clone --branch feature/cellular-handoff "$(repo_url 1503437736)" RoamRun
git clone --branch main "$(repo_url 1503363846)" deploy-ios-roamrun

Read deploy-ios-roamrun/README.md and RoamRun/docs/cellular-handoff.md. Inspect the installer,
LaunchAgent configuration and bundled helper before running them. Verify the RoamRun branch is
feature/cellular-handoff and includes the macOS 27 handoff fixes and optional empty install page
0660c6b47ae2015a06a2e38fea51d6c96fac290f.
Use git merge-base --is-ancestor to allow newer revisions on this branch.
The upstream cask and main branch lack the switch. Do not install them.

3. In the RoamRun checkout, run /usr/bin/python3 -IB scripts/test-handoff.py, make test and make app
SIGN_ID=-. Use the Makefile’s pinned Rust toolchain. Verify with codesign --verify --deep --strict
RoamRun.app and cmp Resources/deploy-ios-bridge RoamRun.app/Contents/Resources/deploy-ios-bridge.
Stop on failure. Quit any other running copy gracefully when idle. Keep a stock installation if
present. Both builds share settings and a bundle ID.

Install the verified app with ditto to "$HOME/Applications/RoamRun Handoff.app". Create parent
directories as needed. Reuse an identical installation. Back up an older matching fork before
replacing it and avoid merging bundles. Verify the installed signature. Compare the installed
Contents/Resources/deploy-ios-bridge byte-for-byte with the updated fork's Resources/deploy-ios-bridge. Link
"$HOME/.local/bin/roamrun" to "$HOME/Applications/RoamRun Handoff.app/Contents/MacOS/RoamRun".
Preserve unrelated destinations and resolve any conflicts with me. Put ~/.local/bin first on PATH in
my shell once. Check command -v roamrun and roamrun version. The version alone cannot distinguish
the fork.

4. In the deploy-ios-roamrun checkout, run /usr/bin/python3 -IB tests/test_deploy.py and
/usr/bin/python3 -IB tests/test_ota.py, then /usr/bin/python3 -IB install.py without sudo. Confirm it selects RoamRun Handoff.app. Verify
deploy-ios --version, the ~/.local/bin/deploy-ios symlink to pkg/deploy.py and all skill links to
pkg/skill under ~/.claude/skills, ~/.agents/skills and ${CODEX_HOME:-$HOME/.codex}/skills. Verify
launchctl print "gui/$(id -u)/local.deploy-ios.retry" and deploy-ios queue. Leave pending jobs
alone. Tell me how to invoke /deploy-ios in Claude Code and $deploy-ios in Codex in a fresh session.

5. Run deploy-ios setup. Confirm the Handoff app is running. Help me connect Tailscale on the Mac
and each intended device to the same tailnet. Guide me through Xcode account setup, USB pairing if
needed, Trust, Developer Mode and local network access. For each device, match the paired device to
the correct Tailscale peer in Add Device, use a unique name and start its bridge. Do not guess
ambiguous mappings. Check deploy-ios devices, deploy-ios status, deploy-ios doctor and roamrun
doctor for each saved name. Verify the iPhone’s detail page has the Cellular handoff switch.
With the bridge local and the global cellular setting enabled, verify Check connection is
available. With USB unplugged and the phone awake on the same Wi-Fi, run that read-only
check from the app. It requires no admin approval. On macOS 27, zero visible IPv4 neighbors
can be normal. Wait for the Bonjour and Xcode checks to finish. Report the final result.
Leave Wi-Fi on even after Connection check passed.
Report optional OTA prerequisites separately from direct readiness.

Check roamrun init --print for the fork's same-Wi-Fi guidance. Compare any existing roamrun
skills with that output. If an older managed copy tells me to change networks, preserve edits
and refresh the relevant copy with roamrun init --client codex or roamrun init --client claude
after verifying the new app. Respect symlinks. Explain when to start a fresh chat.

6. Stop after setup and read-only checks unless I request a live test. Do not change firewall rules,
router settings, tailnet DNS or HTTPS settings, enable Funnel, publish a build, install on a phone
or queue a deployment during setup. Explain the following optional tests.

For a requested OTA setup use the standalone command ./ota in the deployment checkout on
whichever Mac is building. Follow the Private OTA section of the README. Each Mac hosts its own
page. Check the URL with ./ota status and check the intended phones' profile coverage separately.
OTA needs Safari confirmation and works without a live bridge.

For a requested live test, read CELLULAR_HANDOFF.md in the deploy-ios-roamrun checkout.
This fork prepares the tunnel on the Mac's existing Wi-Fi. A second network is unnecessary.
If I already turned Wi-Fi off and the iPhone disappeared, have me rejoin that same Wi-Fi.
Keep Tailscale on at both ends, the phone awake and unlocked, and finish pending jobs first.
Tell me to unplug USB ONLY and confirm wireless Xcode access before trying handoff.
Explain the temporary pairing and Bonjour filter (up to ten minutes) and mobile data use
(keepalive up to one hour). Confirm my approval and let me handle the Mac admin prompt.
Enable Settings → Network → Keep debugging on cellular and start the bridge. At On this Wi-Fi,
use Check connection first. If it fails, inspect the Cellular handoff entries in the selected
phone’s Activity log. After a successful check, switch on Cellular handoff for one iPhone. Keep Wi-Fi on until the handoff panel says Ready
to switch. Verify the panel or ask me to confirm it. A VPN connection or ready=true alone
is insufficient. Only then ask me to turn off Wi-Fi on the phone. Verify Cellular active,
Local filter Released, Tunnel Live and repeated Xcode checks for at least two minutes after
filter release. End with Stop Handoff, rejoin Wi-Fi and verify rollback and local Xcode access.

For a first app test, have me specify the project, scheme and intended devices. Start with
--dry-run, then --build-only. Only with my approval run the install with --no-ota --no-queue
--launch and an explicit --device for each target.

Finish with the installed paths, branches and commit IDs, what passed, what remains unverified and
the next step that needs me. Do not claim a live handoff or deployment succeeded from simulated
tests.
```
