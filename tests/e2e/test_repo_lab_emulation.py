"""Positive and negative repository lifecycle via actual SSH subprocess protocol.

The SSH executable is an isolated emulator: Python file operations execute
against temp VM2 files and DNF output is derived from those actual INI files.
No real host/package-manager/network state is touched.
"""
import json
import os
from pathlib import Path
import sys

import pytest

from core import lab_machine, task_env
from core.execution_target import target_for_task, use_execution_target
from core.validator import ValidationEngine
from tasks import repos
from tasks.registry import TaskRegistry
from validators.safe_executor import SafeCommandExecutor


SSH = r'''
import configparser, json, os, shlex, subprocess, sys
from pathlib import Path
root = Path(os.environ["REPO_FIXTURE"])
assert sys.argv[-2] == "root@practice.fixture.invalid", sys.argv
args = shlex.split(sys.stdin.read())
with (root / "calls.jsonl").open("a") as log:
    log.write(json.dumps(args) + "\n")
def mapped(value):
    assert value.startswith("/etc/yum.repos.d"), value
    return str(root / value.lstrip("/"))
if args[:2] == ["python3", "-c"]:
    op, paths, kwargs = json.loads(args[3])
    if paths:
        paths[0] = mapped(paths[0])
    args[3] = json.dumps([op, paths, kwargs])
    result = subprocess.run(args, capture_output=True, text=True)
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    sys.exit(result.returncode)
if args[0] == "cat":
    path = Path(mapped(args[-1]))
    if not path.is_file():
        sys.exit(1)
    print(path.read_text(), end="")
    sys.exit(0)
if args == ["uname", "-m"]:
    print(os.environ.get("REPO_ARCH", "x86_64"))
    sys.exit(0)
if args[0] == "dnf":
    # The original plugin-facing command may produce subscription warnings or
    # stall. The deterministic query is read-only and inspectable.
    if "--noplugins" not in args and "REPO_FAIL_DNF" not in os.environ:
        print("subscription plugin failed", file=sys.stderr)
        sys.exit(1)
    wanted = "1" if "--enabled" in args else "0"
    if "REPO_FAIL_DNF" in os.environ:
        print("rhcsa-baseos rhcsa-appstream", file=sys.stderr)
        sys.exit(1)
    print("Updating Subscription Management repositories.", file=sys.stderr)
    print("repo id       repo name")
    for file in sorted((root / "etc/yum.repos.d").glob("*.repo")):
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(file)
        except configparser.Error:
            continue
        for section in parser.sections():
            if parser[section].get("enabled", "1") == wanted:
                print(section, parser[section].get("name", "Repo"))
    sys.exit(0)
sys.exit(127)
'''


@pytest.fixture
def repo_vm(tmp_path, monkeypatch):
    vm = tmp_path / "vm2"
    repo_dir = vm / "etc/yum.repos.d"
    repo_dir.mkdir(parents=True)
    system = repo_dir / "redhat.repo"
    original = "[rhel-system-baseos]\nname=System BaseOS\nbaseurl=file:///system\nenabled=1\ngpgcheck=1\n"
    system.write_text(original)
    bin_dir = tmp_path / "fixture-bin"
    bin_dir.mkdir()
    ssh = bin_dir / "ssh"
    ssh.write_text("#!" + sys.executable + "\n" + SSH)
    ssh.chmod(0o700)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("REPO_FIXTURE", str(vm))
    monkeypatch.setattr("core.lab_machine.load_config", lambda: {"host": "practice.fixture.invalid", "user": "root"})
    monkeypatch.setattr("core.nfs_server.load_config", lambda: {"host": "auxiliary.fixture.invalid"})
    original_run = lab_machine.run
    def run(script, **kw):
        if script.startswith("'dnf'"):
            assert kw["timeout"] == repos.REPO_TIMEOUT
        return original_run(script, **kw)
    monkeypatch.setattr(lab_machine, "run", run)
    return repo_dir, system, original, vm / "calls.jsonl"


def repo_text(repo_id, name, url, gpg, key=None, enabled=1):
    text = f"[{repo_id}]\nname = {name}\nbaseurl = {url}\nenabled = {enabled}\ngpgcheck = {gpg}\n"
    return text + (f"gpgkey = {key}\n" if key else "")


ALL = [repos.ConfigureRepoTask, repos.ConfigureRepoGPGTask, repos.EnableDisableRepoTask,
       repos.ConfigureBaseOSAppStreamTask, repos.TroubleshootBrokenRepoTask, repos.AddThirdPartyRepoTask]


@pytest.mark.parametrize("task_class", ALL)
@pytest.mark.parametrize("version", [9, 10])
def test_every_repo_lifecycle(task_class, version, repo_vm, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "get_exam_version", lambda: version)
    arch = "aarch64" if version == 9 else "x86_64"
    monkeypatch.setenv("REPO_ARCH", arch)
    repo_dir, system, original, calls = repo_vm
    task = task_class()
    target, vm_id = target_for_task(task)
    task.set_execution_target(target, vm_id)
    with use_execution_target(target):
        task.generate()
    # The normal setup path registers VM2 and prepares/records only the task.
    state = task_env.setup_task(task, verbose=False)
    assert not state.get("unavailable"), getattr(task, "_resource_error", None)
    assert task.vm_id == "vm2" and task.execution_target.host == "practice.fixture.invalid"
    engine = ValidationEngine()
    assert not engine.validate_task(task).passed
    if isinstance(task, repos.ConfigureBaseOSAppStreamTask):
        # Both sections in a single new file, arbitrary spacing, inline comments,
        # and literal architecture in place of the generated DNF variable.
        path = repo_dir / task.combined_file
        content = repo_text(task.baseos_repo_id, "BaseOS", task.baseos_url.replace("$basearch", arch), 0)
        content += repo_text(task.appstream_repo_id, "AppStream", task.appstream_url, 0)
        path.write_text(content)
    elif isinstance(task, repos.EnableDisableRepoTask):
        path = repo_dir / (task.repo_id + ".repo")
        content = path.read_text().replace("enabled=0", "enabled=1") if task.action == "enable" else path.read_text().replace("enabled=1", "enabled=0")
        path.write_text(content)
    elif isinstance(task, repos.TroubleshootBrokenRepoTask):
        path = repo_dir / (task.repo_id + ".repo")
        content = repo_text(task.repo_id, "Fixed repo", task.correct_url, 1, task.gpg_key_url)
        path.write_text(content)
    else:
        path = repo_dir / (task.repo_id + ".repo")
        gpg = getattr(task, "gpgcheck", 1)
        content = repo_text(task.repo_id, task.repo_name, task.base_url, gpg, getattr(task, "gpg_key_url", None))
        path.write_text(content)
    result = engine.validate_task(task)
    assert result.passed, result.to_dict()
    assert result.score == task.points
    if task.requires_persistence:
        assert engine.validate_persistence(task).passed
    # A real missing/wrong/disabled setting never earns a pass.
    path.write_text(content.replace("baseurl", "incorrect")) if not isinstance(task, repos.EnableDisableRepoTask) else path.write_text(content.replace("enabled=", "wrong="))
    assert not engine.validate_task(task).passed
    path.write_text(content)
    task_env.teardown_task(task, state, verbose=False)
    assert not path.exists()
    assert system.read_text() == original
    assert json.loads(calls.read_text().splitlines()[0])[0] == "python3"


def test_dual_repo_rejects_duplicate_disabled_wrong_gpg_and_plugin_failure(repo_vm, monkeypatch):
    repo_dir, _, _, _ = repo_vm
    task = repos.ConfigureBaseOSAppStreamTask().generate(repo_ids=("rhcsa-baseos", "rhcsa-appstream"))
    task.set_execution_target(*target_for_task(task))
    a, b = repo_dir / "base.repo", repo_dir / "app.repo"
    base = repo_text(task.baseos_repo_id, "BaseOS", task.baseos_url, 0)
    app = repo_text(task.appstream_repo_id, "AppStream", task.appstream_url, 0)
    a.write_text(base)
    b.write_text(app)
    engine = ValidationEngine()
    assert engine.validate_task(task).passed
    for bad in [app.replace("enabled = 1", "enabled = 0"), app.replace("gpgcheck = 0", "gpgcheck = 1"),
                app.replace(task.appstream_repo_id, "other-appstream"), "# " + app]:
        b.write_text(bad)
        assert not engine.validate_task(task).passed
    b.write_text(app + "\n" + base)
    assert not engine.validate_task(task).passed
    b.write_text(app)
    monkeypatch.setenv("REPO_FAIL_DNF", "1")
    result = engine.validate_task(task)
    assert not result.passed and not next(c for c in result.checks if c.name == "repos_visible").passed


def test_dual_repo_standalone_is_still_eligible(monkeypatch):
    monkeypatch.setattr("core.lab_machine.load_config", lambda: None)
    monkeypatch.setattr("core.nfs_server.load_config", lambda: None)
    monkeypatch.setitem(TaskRegistry._tasks, "repos", [repos.ConfigureBaseOSAppStreamTask])
    task = TaskRegistry.get_random_task(category="repos", mode="practice")
    assert task is not None and task.vm_id == "vm1"
    assert task.requires_lab_machine is True


def test_dnf_plugin_free_query_does_not_allow_writes():
    executor = SafeCommandExecutor()
    assert executor.can_execute(["dnf", "--noplugins", "-q", "repolist", "--enabled"])
    assert executor.can_execute(["dnf", "--noplugins", "-q", "repolist", "--disabled"])
    assert not executor.can_execute(["dnf", "--noplugins", "-y", "install", "bash"])
    assert not executor.can_execute(["dnf", "--noplugins", "-q", "repolist", "--setopt=evil"])


def test_remote_validation_gets_network_timeout_not_local_five_seconds(monkeypatch):
    from core.execution_target import lab_target
    from validators.safe_executor import execute_safe
    timeouts = []
    monkeypatch.setattr(lab_machine, "run",
                        lambda script, **kw: (timeouts.append(kw["timeout"]) or 0, "ok"))
    with use_execution_target(lab_target("vm2.fake")):
        execute_safe(["id", "root"])
        execute_safe(["id", "root"], timeout=7)
    assert timeouts == [30, 7]
