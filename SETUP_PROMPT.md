# Set up another Mac

Copy the entire block into Codex or Claude Code on the target Mac. It covers a fresh install and checks existing installations before reuse. Physical device tests are optional.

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
feature/cellular-handoff and contains the tested commit 3f9be05152c1803e58e775f946532b9a76d2c335.
The upstream cask and main branch lack the switch. Do not install them.

3. In the RoamRun checkout, run /usr/bin/python3 -IB scripts/test-handoff.py, make test and make app
SIGN_ID=-. Use the Makefile’s pinned Rust toolchain. Verify with codesign --verify --deep --strict
RoamRun.app and cmp Resources/deploy-ios-bridge RoamRun.app/Contents/Resources/deploy-ios-bridge.
Stop on failure. Quit any other running copy gracefully when idle. Keep a stock installation if
present. Both builds share settings and a bundle ID.

Install the verified app with ditto to "$HOME/Applications/RoamRun Handoff.app". Create parent
directories as needed. Reuse an identical installation. Back up an older matching fork before
replacing it and avoid merging bundles. Verify the installed signature and helper. Link
"$HOME/.local/bin/roamrun" to "$HOME/Applications/RoamRun Handoff.app/Contents/MacOS/RoamRun".
Preserve unrelated destinations and resolve any conflicts with me. Put ~/.local/bin first on PATH in
my shell once. Check command -v roamrun and roamrun version. The version alone cannot distinguish
the fork.

4. In the deploy-ios-roamrun checkout, run /usr/bin/python3 -IB tests/test_deploy.py and then
/usr/bin/python3 -IB install.py without sudo. Confirm it selects RoamRun Handoff.app. Verify
deploy-ios --version, the ~/.local/bin/deploy-ios symlink to pkg/deploy.py and all skill links to
pkg/skill under ~/.claude/skills, ~/.agents/skills and ${CODEX_HOME:-$HOME/.codex}/skills. Verify
launchctl print "gui/$(id -u)/local.deploy-ios.retry" and deploy-ios queue. Leave pending jobs
alone. Tell me how to invoke /deploy-ios in Claude Code and $deploy-ios in Codex in a fresh session.

5. Run deploy-ios setup. Confirm the Handoff app is running. Help me connect Tailscale on the Mac
and each intended device to the same tailnet. Guide me through Xcode account setup, USB pairing if
needed, Trust, Developer Mode and local network access. For each device, match the paired device to
the correct Tailscale peer in Add Device, use a unique name and start its bridge. Do not guess
ambiguous mappings. Check deploy-ios devices, deploy-ios status, deploy-ios doctor and roamrun
doctor for each saved name. Verify the iPhone's detail page has the Cellular handoff switch. Report
optional OTA prerequisites separately from direct readiness.

6. Stop after setup and read-only checks unless I request a live test. Do not change firewall rules,
router settings, tailnet DNS or HTTPS settings, enable Funnel, publish a build, install on a phone
or queue a deployment during setup. Explain the following optional tests.

For a cellular test, confirm the phone and I are ready for a temporary Mac filter and mobile data
use. Start on the same Wi-Fi, Tailscale on both, no USB, phone awake and unlocked, no pending jobs.
Enable Settings → Network → Keep debugging on cellular. At On this Wi-Fi, switch on Cellular handoff
for one iPhone. I approve the Mac prompt. Local pairing and Bonjour for that phone can be filtered
for up to ten minutes. Tell me to turn Wi-Fi off on the phone only when Ready to switch appears.
Check Cellular active, Local filter Released, Tunnel Live and repeated successful Xcode checks after
release. Keepalive can use cellular data for up to one hour. End the test with Stop Handoff, have me
rejoin Wi-Fi and verify local access. A new session requires Wi-Fi.

For a first app test, have me specify the project, scheme and intended devices. Start with
--dry-run, then --build-only. Only with my approval run the install with --no-ota --no-queue
--launch and an explicit --device for each target.

Finish with the installed paths, branches and commit IDs, what passed, what remains unverified and
the next step that needs me. Do not claim a live handoff or deployment succeeded from simulated
tests.
```
