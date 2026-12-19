#!/usr/bin/python3
"""Link the deploy-ios command and skills and install the user retry agent."""
import os
from pathlib import Path
import plistlib
import runpy
import subprocess as sp
import tempfile

home = Path.home()
project = Path(__file__).resolve().parent
src = project / "pkg"
root = home / "Library/Application Support/DeployIOS"
codex = Path(os.environ.get("CODEX_HOME") or (home / ".codex")) / "skills/deploy-ios"
links = [home / ".claude/skills/deploy-ios", home / ".agents/skills/deploy-ios"]
cli = home / ".local/bin/deploy-ios"
label = "local.deploy-ios.retry"
agent = home / ("Library/LaunchAgents/" + label + ".plist")
launch = "/bin/launchctl"
domain = "gui/" + str(os.getuid())
os.umask(0o077)


def write(path, data, mode):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
        os.fchmod(f.fileno(),mode)
    os.replace(f.name, path)


def link_checkout():
    skill = src / "skill"
    targets = {cli: src / "deploy.py", codex: skill}
    targets.update(dict.fromkeys(links, skill))
    if not os.access(targets[cli], os.X_OK) or not (skill / "SKILL.md").is_file():
        raise SystemExit("Check that pkg/deploy.py is executable and pkg/skill/SKILL.md exists.")
    # Check every destination before migrating the previous copy-based installation.
    legacy = root / "deploy.py"
    old_launcher = b'#!/bin/sh\nexec /usr/bin/python3 -IB "$HOME/Library/Application Support/DeployIOS/deploy.py" "$@"\n'
    previous = {}
    for dest, target in targets.items():
        if dest.is_symlink():
            old_skill_link = dest in links and Path(os.readlink(dest)) == codex
            if dest.resolve() != target and not old_skill_link:
                raise SystemExit(f"Unrelated link at {dest}. No changes made.")
        elif dest.exists():
            saved_skill = dest / "SKILL.md"
            if dest == cli and dest.is_file() and dest.read_bytes() == old_launcher:
                previous[dest] = "launcher"
            elif (dest == codex and saved_skill.is_file()
                  and saved_skill.read_bytes() == (skill / "SKILL.md").read_bytes()):
                previous[dest] = "skill"
            else:
                raise SystemExit(f"Unexpected installation at {dest}. No changes made.")
    if previous:
        backup = Path(tempfile.mkdtemp(prefix="before-links-", dir=root))
        print("Previous installation saved in", backup)
    for dest, target in targets.items():
        dest.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        if dest.is_symlink() and Path(os.readlink(dest)) == target:
            continue
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            new_link = Path(tmp) / "link"
            new_link.symlink_to(target, target_is_directory=target.is_dir())
            if dest in previous:
                dest.rename(backup / previous[dest])
            try:
                os.replace(new_link, dest)
            except OSError:
                if dest in previous:
                    (backup / previous[dest]).rename(dest)
                raise
    if cli in previous and legacy.is_file() and not legacy.is_symlink():
        legacy.rename(backup / "deploy.py")


def main():
    if os.getuid() == 0:
        raise SystemExit("Run under the Mac login user without sudo.")
    # Use the same selection as the isolated retry worker, independent of shell PATH.
    deploy = runpy.run_path(str(src / "deploy.py"))
    app, binary = Path(deploy["RR_APP"]), Path(deploy["RR"])
    if not app.is_dir() or not binary.is_file() or not os.access(binary, os.X_OK):
        raise SystemExit("Install RoamRun Handoff.app in ~/Applications first. See README.md.")
    print("Selected app", app.name)
    if not (root / ".installed").is_file():
        for path in [cli, codex, *links, agent, root / "deploy.py"]:
            if os.path.lexists(path):
                raise SystemExit(f"Another installation exists at {path}, leaving it unchanged.")
    root.mkdir(exist_ok=True,mode=0o700,parents=True)
    (root / "queue").mkdir(exist_ok=True,mode=0o700)
    link_checkout()
    config = dict(Label=label, ProgramArguments=[str(cli),"retry","--due"],
                  ProcessType="Background", RunAtLoad=True, StartInterval=60, Umask=0o077,
                  EnvironmentVariables={"HOME":str(home),"PATH":"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
                  StandardOutPath=str(root / "retry.log"),StandardErrorPath=str(root / "retry-errors.log"))
    write(agent,plistlib.dumps(config),0o600)
    write(root / ".installed",b"deploy-ios\n",0o600)
    sp.run(["/usr/bin/plutil","-lint",str(agent)],check=True)
    if sp.run([launch,"print",domain+"/"+label],capture_output=True).returncode == 0:
        if list((root/"queue").glob("*/job.json")):
            print("Pending work exists. Existing agent retained and will use the updated command.")
            return
        sp.run([launch,"bootout",domain+"/"+label],check=True)
    sp.run([launch,"bootstrap",domain,str(agent)],check=True)
    print("Installed deploy-ios, shared Claude/Codex skill, and login retry agent.")


if __name__=="__main__":
    main()
