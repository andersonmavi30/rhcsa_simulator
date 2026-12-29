"""
Repository management tasks for RHCSA EX200 v10 exam.
Covers configuring, enabling, disabling, and troubleshooting DNF repositories.
"""

from core import target_fs

import configparser
import random
import re
import logging
from config import settings
from tasks.base import BaseTask
from tasks.registry import TaskRegistry
from core.validator import ValidationCheck, ValidationResult
from validators.safe_executor import execute_safe


logger = logging.getLogger(__name__)


# Real, reachable RHEL 10-compatible repositories. Every base_url was verified
# to serve repodata/repomd.xml and every gpg_key_url to return 200 (2026-06).
#
# Why real URLs instead of http://content.example.com/... : an *enabled* repo
# whose baseurl can't be reached makes EVERY subsequent `dnf` operation fail
# ("Failed to download metadata for repo ..."), so configuring a fake repo
# would silently break the package-install tasks elsewhere in the exam. With
# real mirrors the repo the candidate configures actually works and `dnf
# repolist` / `dnf install` keep functioning. Tasks cycle through this pool.
#
# gpg_key_url is None where no stable key URL was verified; those entries are
# used only for gpgcheck=0 scenarios.
REAL_REPOS = [
    {'repo_id': 'rocky10-baseos', 'repo_name': 'Rocky Linux 10 - BaseOS',
     'base_url': 'https://dl.rockylinux.org/pub/rocky/10/BaseOS/x86_64/os/',
     'gpg_key_url': 'https://dl.rockylinux.org/pub/rocky/RPM-GPG-KEY-Rocky-10'},
    {'repo_id': 'rocky10-appstream', 'repo_name': 'Rocky Linux 10 - AppStream',
     'base_url': 'https://dl.rockylinux.org/pub/rocky/10/AppStream/x86_64/os/',
     'gpg_key_url': 'https://dl.rockylinux.org/pub/rocky/RPM-GPG-KEY-Rocky-10'},
    {'repo_id': 'rocky10-crb', 'repo_name': 'Rocky Linux 10 - CRB',
     'base_url': 'https://dl.rockylinux.org/pub/rocky/10/CRB/x86_64/os/',
     'gpg_key_url': 'https://dl.rockylinux.org/pub/rocky/RPM-GPG-KEY-Rocky-10'},
    {'repo_id': 'rocky10-extras', 'repo_name': 'Rocky Linux 10 - Extras',
     'base_url': 'https://dl.rockylinux.org/pub/rocky/10/extras/x86_64/os/',
     'gpg_key_url': 'https://dl.rockylinux.org/pub/rocky/RPM-GPG-KEY-Rocky-10'},
    {'repo_id': 'rocky10-devel', 'repo_name': 'Rocky Linux 10 - Devel',
     'base_url': 'https://dl.rockylinux.org/pub/rocky/10/devel/x86_64/os/',
     'gpg_key_url': 'https://dl.rockylinux.org/pub/rocky/RPM-GPG-KEY-Rocky-10'},
    {'repo_id': 'alma10-baseos', 'repo_name': 'AlmaLinux 10 - BaseOS',
     'base_url': 'https://repo.almalinux.org/almalinux/10/BaseOS/x86_64/os/',
     'gpg_key_url': 'https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux-10'},
    {'repo_id': 'alma10-appstream', 'repo_name': 'AlmaLinux 10 - AppStream',
     'base_url': 'https://repo.almalinux.org/almalinux/10/AppStream/x86_64/os/',
     'gpg_key_url': 'https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux-10'},
    {'repo_id': 'alma10-crb', 'repo_name': 'AlmaLinux 10 - CRB',
     'base_url': 'https://repo.almalinux.org/almalinux/10/CRB/x86_64/os/',
     'gpg_key_url': 'https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux-10'},
    {'repo_id': 'alma10-extras', 'repo_name': 'AlmaLinux 10 - Extras',
     'base_url': 'https://repo.almalinux.org/almalinux/10/extras/x86_64/os/',
     'gpg_key_url': 'https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux-10'},
    {'repo_id': 'epel', 'repo_name': 'Extra Packages for Enterprise Linux 10',
     'base_url': 'https://dl.fedoraproject.org/pub/epel/10/Everything/x86_64/',
     'gpg_key_url': 'https://dl.fedoraproject.org/pub/epel/RPM-GPG-KEY-EPEL-10'},
    {'repo_id': 'epel9', 'repo_name': 'Extra Packages for Enterprise Linux 9',
     'base_url': 'https://dl.fedoraproject.org/pub/epel/9/Everything/x86_64/',
     'gpg_key_url': 'https://dl.fedoraproject.org/pub/epel/RPM-GPG-KEY-EPEL-9'},
    {'repo_id': 'grafana', 'repo_name': 'Grafana OSS',
     'base_url': 'https://rpm.grafana.com/',
     'gpg_key_url': 'https://rpm.grafana.com/gpg.key'},
    {'repo_id': 'nodesource-nodejs', 'repo_name': 'Node.js 22.x',
     'base_url': 'https://rpm.nodesource.com/pub_22.x/nodistro/nodejs/x86_64/',
     'gpg_key_url': None},
    {'repo_id': 'vscode', 'repo_name': 'Visual Studio Code',
     'base_url': 'https://packages.microsoft.com/yumrepos/vscode/',
     'gpg_key_url': 'https://packages.microsoft.com/keys/microsoft.asc'},
    {'repo_id': 'kubernetes', 'repo_name': 'Kubernetes v1.31',
     'base_url': 'https://pkgs.k8s.io/core:/stable:/v1.31/rpm/',
     'gpg_key_url': 'https://pkgs.k8s.io/core:/stable:/v1.31/rpm/repodata/repomd.xml.key'},
    {'repo_id': 'hashicorp', 'repo_name': 'HashiCorp Stable',
     'base_url': 'https://rpm.releases.hashicorp.com/RHEL/10/x86_64/stable/',
     'gpg_key_url': 'https://rpm.releases.hashicorp.com/gpg'},
    {'repo_id': 'docker-ce', 'repo_name': 'Docker CE Stable',
     'base_url': 'https://download.docker.com/linux/rhel/10/x86_64/stable/',
     'gpg_key_url': 'https://download.docker.com/linux/rhel/gpg'},
    {'repo_id': 'elrepo', 'repo_name': 'ELRepo.org Community Enterprise Linux Repository',
     'base_url': 'https://elrepo.org/linux/elrepo/el10/x86_64/',
     'gpg_key_url': 'https://www.elrepo.org/RPM-GPG-KEY-elrepo.org'},
    {'repo_id': 'rpmfusion-free', 'repo_name': 'RPM Fusion Free Updates',
     'base_url': 'https://download1.rpmfusion.org/free/el/updates/10/x86_64/',
     'gpg_key_url': None},
    {'repo_id': 'pgdg17', 'repo_name': 'PostgreSQL 17 for RHEL 10',
     'base_url': 'https://download.postgresql.org/pub/repos/yum/17/redhat/rhel-10-x86_64/',
     'gpg_key_url': None},
    {'repo_id': 'mariadb', 'repo_name': 'MariaDB 11.4',
     'base_url': 'https://yum.mariadb.org/11.4/rhel/10/x86_64/',
     'gpg_key_url': 'https://yum.mariadb.org/RPM-GPG-KEY-MariaDB'},
    {'repo_id': 'nginx', 'repo_name': 'nginx stable',
     'base_url': 'https://nginx.org/packages/rhel/10/x86_64/',
     'gpg_key_url': 'https://nginx.org/keys/nginx_signing.key'},
    {'repo_id': 'tailscale', 'repo_name': 'Tailscale Stable',
     'base_url': 'https://pkgs.tailscale.com/stable/rhel/10/x86_64/',
     'gpg_key_url': 'https://pkgs.tailscale.com/stable/rhel/10/repo.gpg'},
    {'repo_id': 'packages-microsoft-com-prod', 'repo_name': 'Microsoft Production',
     'base_url': 'https://packages.microsoft.com/rhel/10/prod/',
     'gpg_key_url': 'https://packages.microsoft.com/keys/microsoft.asc'},
    {'repo_id': 'google-cloud-cli', 'repo_name': 'Google Cloud CLI',
     'base_url': 'https://packages.cloud.google.com/yum/repos/cloud-sdk-el9-x86_64/',
     'gpg_key_url': 'https://packages.cloud.google.com/yum/doc/yum-key.gpg'},
]

# Subset that has a verified GPG key, for tasks that require gpgcheck=1 + gpgkey.
REAL_REPOS_WITH_GPG = [r for r in REAL_REPOS if r.get('gpg_key_url')]



REPO_DIR = "/etc/yum.repos.d"
REPO_TIMEOUT = 90


def _mirror_configs():
    """Build version/architecture-independent exercise URLs; DNF expands
    $basearch on the practice machine, not the controller."""
    version = settings.get_exam_version()
    result = []
    for provider, host, root, key in (
        ("rocky", "https://dl.rockylinux.org", "/pub/rocky", "RPM-GPG-KEY-Rocky"),
        ("alma", "https://repo.almalinux.org", "/almalinux", "RPM-GPG-KEY-AlmaLinux"),
    ):
        for channel in ("BaseOS", "AppStream", "CRB", "extras"):
            result.append({
                "repo_id": f"{provider}{version}-{channel.lower()}",
                "repo_name": f"{provider.title()} Linux {version} {channel}",
                "base_url": f"{host}{root}/{version}/{channel}/$basearch/os/",
                "gpg_key_url": f"{host}{root}/{key}-{version}",
            })
    return result


def _epel_config():
    version = settings.get_exam_version()
    return {"repo_id": f"epel{version}", "repo_name": f"EPEL {version}",
            "base_url": f"https://dl.fedoraproject.org/pub/epel/{version}/Everything/$basearch/",
            "gpg_key_url": f"https://dl.fedoraproject.org/pub/epel/RPM-GPG-KEY-EPEL-{version}"}


def _config(params, namespace, third_party=False):
    if "config" in params:
        return dict(params["config"])
    candidates = ([_epel_config()] + [r for r in REAL_REPOS_WITH_GPG
                    if r["repo_id"] in {"grafana", "vscode"}]
                  if third_party else _mirror_configs() + [_epel_config()])
    config = dict(random.choice(candidates))
    config["repo_id"] = f"rhcsa-{namespace}-{config['repo_id']}"
    return config


def _parse(text):
    parser = configparser.ConfigParser(interpolation=None, strict=True,
                                       inline_comment_prefixes=("#", ";"))
    parser.read_string(text)
    return {section: dict(parser.items(section, raw=True)) for section in parser.sections()}


def _read(path):
    result = execute_safe(["cat", path])
    if not result.success:
        return None
    try:
        return _parse(result.stdout)
    except configparser.Error:
        return None


def _repo_files():
    try:
        return sorted(name for name in target_fs.listdir(REPO_DIR)
                      if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_.+-]+\.repo", name))
    except FileNotFoundError:
        return []


def _matches(repo_id, files=None):
    matches = []
    for name in _repo_files() if files is None else files:
        sections = _read(f"{REPO_DIR}/{name}")
        if sections is not None and repo_id in sections:
            matches.append(sections[repo_id])
    return matches


def _find(repo_id, files=None):
    """Return exactly one definition; duplicate IDs are never evidence."""
    matches = _matches(repo_id, files)
    return matches[0] if len(matches) == 1 else None


def _basearch():
    result = execute_safe(["uname", "-m"])
    value = result.stdout.strip()
    return value if result.success and re.fullmatch(r"[A-Za-z0-9_]+", value) else None


def _url_matches(observed, expected):
    if not observed or not expected or len(observed.split()) != 1:
        return False
    if "$basearch" in observed or "$basearch" in expected or "${basearch}" in observed:
        observed = observed.replace("${basearch}", "$basearch")
        if observed.rstrip("/") == expected.rstrip("/"):
            return True
        arch = _basearch()
        if not arch:
            return False
        observed = observed.replace("$basearch", arch)
        expected = expected.replace("$basearch", arch)
    return observed.rstrip("/") == expected.rstrip("/")


def _check(name, ok, points, message, partial=0):
    return ValidationCheck(name=name, passed=bool(ok), points=points if ok else partial,
                           max_points=points, message=message)


def _result(task, checks):
    return ValidationResult(task.id, all(c.passed for c in checks),
                            sum(c.points for c in checks), task.points, checks)


def _enabled(section):
    return section is not None and section.get("enabled", "").lower() in {"1", "true", "yes"}


def _gpg(section, expected):
    return section is not None and section.get("gpgcheck", "").lower() in (
        {"1", "true", "yes"} if expected else {"0", "false", "no"})


def _query_repos(enabled=True):
    """A repolist is a read-only query, not a metadata/download operation.
    Disable subscription-manager plugins for the task-owned exercise repos.
    Accept only actual stdout rows on exit zero, never text from stderr."""
    flag = "--enabled" if enabled else "--disabled"
    result = execute_safe(["dnf", "--noplugins", "-q", "repolist", flag], timeout=REPO_TIMEOUT)
    if not result.success and result.returncode not in (124, 126, 127, 255):
        # Alternative DNF implementations may not support the plugin switch.
        # Still require exit zero and exact stdout IDs.
        result = execute_safe(["dnf", "repolist", flag], timeout=REPO_TIMEOUT)
    if not result.success:
        problem = result.error_message or result.stderr or f"exit {result.returncode}"
        return None, str(problem).strip().splitlines()[-1][:240]
    ids = set()
    for line in result.stdout.splitlines():
        fields = line.split(maxsplit=1)
        if fields and re.fullmatch(r"[A-Za-z0-9_.:+-]+", fields[0]):
            ids.add(fields[0])
    return ids, ""


def _visibility(ids, enabled=True):
    found, error = _query_repos(enabled)
    return found is not None and set(ids) <= found, error


def _write_fixture(repo_id, text):
    path = f"{REPO_DIR}/{repo_id}.repo"
    if target_fs.lexists(path):
        raise RuntimeError(f"Refusing to overwrite existing {path}")
    target_fs.write_text(path, text)


def cleanup_owned_repos(info):
    """Delete only new, recorded practice files with dedicated repo IDs;
    never remove, rewrite, or disable distribution/user repositories."""
    ids = set(info.get("repo_ids", []))
    if not ids or not all(re.fullmatch(r"rhcsa-[A-Za-z0-9_.-]+", rid) for rid in ids):
        raise RuntimeError("Invalid repository recovery ownership")
    before = set(info.get("original_files", []))
    owned_names = {f"{rid}.repo" for rid in ids} | {info.get("combined_file", "")}
    for name in _repo_files():
        path = f"{REPO_DIR}/{name}"
        sections = _read(path)
        matches = sections is not None and bool(ids.intersection(sections))
        if name in before:
            if matches:
                raise RuntimeError(f"Practice repository added to pre-existing {name}; preserve file")
            continue
        if not matches and name not in owned_names:
            continue
        if target_fs.islink(path) or not target_fs.isfile(path):
            raise RuntimeError(f"Unexpected repository file type: {name}")
        if sections is None:
            # An invalid candidate file at a reserved, originally absent
            # name still belongs to this task. Confirm it is readable first.
            if name not in owned_names:
                raise RuntimeError(f"Unexpected repository file {name}")
            text = target_fs.read_text(path)
            try:
                sections = _parse(text)
            except configparser.Error:
                # Do not remove a file containing any recognizable foreign
                # section, even when the overall INI syntax is invalid.
                headers = re.findall(r"(?m)^\s*\[([^]\n]+)\]", text)
                if set(headers) - ids:
                    raise RuntimeError(f"Foreign section in malformed {name}; preserve file")
                sections = {}
        if not set(sections).issubset(ids):
            raise RuntimeError(f"Unrelated repository section in {name}; preserve file")
        target_fs.remove(path)
    return "Removed only recorded practice repositories"


class _RepoTask(BaseTask):
    execution_role = "practice_vm"
    has_setup = True
    required_packages = ["dnf"]

    def _ids(self):
        return [self.repo_id]

    def setup_environment(self):
        from tasks.troubleshooting import load_fault_state, save_fault_state
        # All default generated exercises own dedicated IDs. Explicit custom
        # IDs can be graded read-only, but are never automatically modified.
        ids = self._ids()
        if not all(re.fullmatch(r"rhcsa-[A-Za-z0-9_.-]+", rid) for rid in ids):
            raise RuntimeError("Repository setup requires simulator-owned IDs")
        files = _repo_files()
        if any(_matches(rid, files) or f"{rid}.repo" in files for rid in ids):
            raise RuntimeError("Repository ID or filename already exists; preserve existing configuration")
        combined = getattr(self, "combined_file", "")
        if combined and combined in files:
            raise RuntimeError("Combined repository file already exists")
        if load_fault_state(self.id):
            raise RuntimeError("Previous repository recovery is still pending")
        save_fault_state(self.id, {"restore_type": "owned_repos", "repo_ids": ids,
                                   "original_files": files, "combined_file": combined})
        self._fixture()
        return True, "Dedicated repository environment prepared"

    def _fixture(self):
        pass

    def _section(self):
        filename = f"{self.repo_id}.repo"
        files = _repo_files()
        if filename not in files:
            return None
        sections = _read(f"{REPO_DIR}/{filename}")
        if sections is None or self.repo_id not in sections:
            return None
        return _find(self.repo_id, files)


@TaskRegistry.register("repos")
class ConfigureRepoTask(_RepoTask):
    def __init__(self):
        super().__init__("repo_configure_001", "repos", "exam", 10)
        self.requires_persistence = True

    def generate(self, **params):
        config = _config(params, "configure")
        self.repo_id, self.repo_name, self.base_url = (config[k] for k in ("repo_id", "repo_name", "base_url"))
        self.gpgcheck = params.get("gpgcheck", random.choice([0, 1]))
        self.params = {"config": config, "gpgcheck": self.gpgcheck}
        self.description = (f"Configure a DNF repository:\n  - ID: {self.repo_id}\n"
                            f"  - Name: {self.repo_name}\n  - Base URL: {self.base_url}\n"
                            f"  - enabled=1, gpgcheck={self.gpgcheck}\n"
                            f"  - Create {REPO_DIR}/{self.repo_id}.repo")
        self.hints = ["Use an INI [repoid] section with name, baseurl, enabled and gpgcheck.",
                      "DNF expands $basearch on the target. Verify with dnf repolist."]
        return self

    def validate(self):
        section = self._section()
        ok = section is not None
        base = (section or {}).get("baseurl", "")
        url_ok = _url_matches(base, self.base_url)
        configured = ok and (section or {}).get("name") == self.repo_name and url_ok and _gpg(section, self.gpgcheck) and _enabled(section)
        visible, error = _visibility([self.repo_id]) if configured else (False, "")
        return _result(self, [
            _check("repo_file_exists", ok, 3, "Repository file and exact section"),
            _check("repo_section_header", ok and (section or {}).get("name") == self.repo_name,
                   2, "Exact repository ID and name"),
            _check("baseurl_configured", url_ok, 3,
                   "Expected Base URL", partial=1 if base and not url_ok else 0),
            _check("gpgcheck_setting", _gpg(section, self.gpgcheck) and _enabled(section) and visible,
                   2, error or "Correct enabled and GPG settings, exact ID visible in DNF"),
        ])


@TaskRegistry.register("repos")
class ConfigureRepoGPGTask(_RepoTask):
    def __init__(self):
        super().__init__("repo_gpg_001", "repos", "exam", 12)
        self.requires_persistence = True

    def generate(self, **params):
        config = _config(params, "gpg")
        self.repo_id, self.repo_name, self.base_url, self.gpg_key_url = (
            config[k] for k in ("repo_id", "repo_name", "base_url", "gpg_key_url"))
        self.params = {"config": config}
        self.description = (f"Configure a DNF repository with GPG verification:\n  - ID: {self.repo_id}\n"
                            f"  - Name: {self.repo_name}\n  - Base URL: {self.base_url}\n"
                            f"  - GPG key: {self.gpg_key_url}\n  - enabled=1 and gpgcheck=1\n"
                            f"  - Create {REPO_DIR}/{self.repo_id}.repo")
        self.hints = ["Create the section with name, baseurl, enabled=1, gpgcheck=1 and gpgkey.",
                      "Verify with dnf repolist."]
        return self

    def validate(self):
        section = self._section()
        data = section or {}
        configured = data.get("name") == self.repo_name and _url_matches(data.get("baseurl"), self.base_url) and _enabled(section) and _gpg(section, 1) and _url_matches(data.get("gpgkey"), self.gpg_key_url)
        visible, error = _visibility([self.repo_id]) if configured else (False, "")
        return _result(self, [
            _check("repo_file_exists", section is not None, 2, "Repository file and section"),
            _check("repo_section", data.get("name") == self.repo_name, 2, "Correct name"),
            _check("baseurl_correct", _url_matches(data.get("baseurl"), self.base_url), 3, "Correct Base URL"),
            _check("gpgcheck_enabled", _enabled(section) and _gpg(section, 1) and visible, 2, error or "Enabled, GPG checked and visible in DNF"),
            _check("gpgkey_configured", _url_matches(data.get("gpgkey"), self.gpg_key_url), 3, "Exact GPG key"),
        ])


@TaskRegistry.register("repos")
class EnableDisableRepoTask(_RepoTask):
    def __init__(self):
        super().__init__("repo_enable_disable_001", "repos", "easy", 6)
        self.requires_persistence = True

    def generate(self, **params):
        self.repo_name = self.repo_id = params.get("repo", "rhcsa-toggle")
        self.action = params.get("action", random.choice(["enable", "disable"]))
        if self.action not in {"enable", "disable"}:
            raise ValueError("Unsupported repository action")
        self.params = {"repo": self.repo_id, "action": self.action}
        self.description = f"{self.action.title()} the dedicated repository {self.repo_id} persistently."
        self.hints = [f"Edit {REPO_DIR}/{self.repo_id}.repo and set enabled={'1' if self.action == 'enable' else '0'}.",
                      "Verify with dnf repolist --all."]
        return self

    def _fixture(self):
        config = _mirror_configs()[0]
        _write_fixture(self.repo_id, f"[{self.repo_id}]\nname=RHCSA toggle exercise\n"
                       f"baseurl={config['base_url']}\ngpgcheck=1\ngpgkey={config['gpg_key_url']}\n"
                       f"enabled={0 if self.action == 'enable' else 1}\n")

    def validate(self):
        section = self._section()
        expected = self.action == "enable"
        state = section is not None and section.get("enabled", "").lower() in (
            {"1", "true", "yes"} if expected else {"0", "false", "no"})
        visible, error = _visibility([self.repo_id], expected) if state else (False, "")
        return _result(self, [_check("repo_state", state and visible, 6,
                                      error or f"Exact repo {self.repo_id} in requested state")])


@TaskRegistry.register("repos")
class ConfigureBaseOSAppStreamTask(_RepoTask):
    # This task works in a standalone lab as well; VM2 is always selected
    # when it has been registered. The legacy metadata flag is explicit.
    requires_lab_machine = True
    supports_standalone = True

    def __init__(self):
        super().__init__("repo_baseos_appstream_001", "repos", "exam", 15)
        self.requires_persistence = True
        self.requires_lab_machine = True
        self.tags = ["exam-seen"]

    def generate(self, **params):
        version = settings.get_exam_version()
        self.server_url = params.get("server_url", random.choice([
            f"https://dl.rockylinux.org/pub/rocky/{version}",
            f"https://repo.almalinux.org/almalinux/{version}",
        ])).rstrip("/")
        self.baseos_url = params.get("baseos_url", f"{self.server_url}/BaseOS/$basearch/os/")
        self.appstream_url = params.get("appstream_url", f"{self.server_url}/AppStream/$basearch/os/")
        defaults = params.get("repo_ids", ("rhcsa-baseos", "rhcsa-appstream"))
        self.baseos_repo_id = params.get("baseos_repo_id", defaults[0])
        self.appstream_repo_id = params.get("appstream_repo_id", defaults[1])
        self.combined_file = "rhcsa-baseos-appstream.repo"
        self.params = {"server_url": self.server_url, "baseos_url": self.baseos_url,
                       "appstream_url": self.appstream_url, "repo_ids": self._ids()}
        self.description = (f"Configure both BaseOS and AppStream repositories:\n  - Content server: {self.server_url}\n"
                            f"  - BaseOS ID: {self.baseos_repo_id}\n    URL: {self.baseos_url}\n"
                            f"  - AppStream ID: {self.appstream_repo_id}\n    URL: {self.appstream_url}\n"
                            "  - Both enabled, gpgcheck=0 (exercise only). Create new .repo files; never edit system repositories.")
        self.hints = [f"Use {REPO_DIR}/{self.combined_file} or separate {self.baseos_repo_id}.repo and {self.appstream_repo_id}.repo.",
                      "Each section needs name, baseurl, enabled=1, gpgcheck=0. DNF expands $basearch.",
                      "Verify: dnf repolist"]
        return self

    def _ids(self):
        return [self.baseos_repo_id, self.appstream_repo_id]

    def validate(self):
        files = _repo_files()
        base = _find(self.baseos_repo_id, files)
        app = _find(self.appstream_repo_id, files)
        checks = []
        for name, section, url in [("baseos", base, self.baseos_url), ("appstream", app, self.appstream_url)]:
            checks.extend([
                _check(f"{name}_repo_file", section is not None and bool((section or {}).get("name")),
                       3, f"{name}: exact, unique repository section and name"),
                _check(f"{name}_baseurl", _url_matches((section or {}).get("baseurl"), url),
                       3, f"{name}: correct Base URL"),
            ])
        config_ok = all(_enabled(section) and _gpg(section, 0) for section in (base, app))
        visible, error = _visibility(self._ids()) if config_ok else (False, "")
        checks.append(_check("repos_visible", config_ok and visible, 3,
                             error or "Both exact IDs enabled, gpgcheck=0 and visible in DNF"))
        return _result(self, checks)


@TaskRegistry.register("repos")
class TroubleshootBrokenRepoTask(_RepoTask):
    def __init__(self):
        super().__init__("repo_troubleshoot_001", "repos", "hard", 15)

    def generate(self, **params):
        config = _mirror_configs()[0]
        mode = random.choice(["wrong_url", "missing_baseurl", "disabled", "bad_gpgkey", "typo_enabled"])
        default = {"repo_id": f"rhcsa-broken-{mode}", "break_type": mode,
                   "correct_url": config["base_url"], "broken_url": "",
                   "gpg_key_url": config["gpg_key_url"]}
        scenario = params.get("scenario", default)
        self.repo_id, self.break_type, self.correct_url = (scenario[k] for k in ("repo_id", "break_type", "correct_url"))
        self.broken_url = scenario.get("broken_url", "")
        self.gpg_key_url = scenario.get("gpg_key_url", config["gpg_key_url"])
        self.repo_file = f"{REPO_DIR}/{self.repo_id}.repo"
        self.params = {"scenario": scenario}
        self.description = (f"Repair the dedicated repository {self.repo_file}.\n"
                            f"  - ID: {self.repo_id}; expected Base URL: {self.correct_url}\n"
                            f"  - Enable repository and set gpgcheck=1, gpgkey={self.gpg_key_url}.")
        self.hints = ["Inspect the actual INI section, URL, enabled setting and GPG key.",
                      "Verify with dnf repolist. Do not change system repositories."]
        return self

    def _fixture(self):
        url = self.correct_url
        if self.break_type == "wrong_url":
            url = self.broken_url or self.correct_url.replace("/BaseOS/", "/incorrect/")
        elif self.break_type == "missing_baseurl":
            url = ""
        key = "file:///nonexistent" if self.break_type == "bad_gpgkey" else self.gpg_key_url
        # Disabled while broken, so unrelated package tasks remain usable.
        _write_fixture(self.repo_id, f"[{self.repo_id}]\nname=RHCSA broken repository\n"
                       f"baseurl={url}\nenabled=0\ngpgcheck=1\ngpgkey={key}\n")

    def validate(self):
        section = self._section()
        data = section or {}
        valid_key = _gpg(section, 1) and _url_matches(data.get("gpgkey"), self.gpg_key_url)
        enabled = _enabled(section)
        visible, error = _visibility([self.repo_id]) if enabled else (False, "")
        return _result(self, [
            _check("repo_file_exists", section is not None, 2, "Exact repository file and section"),
            _check("repo_section", bool(data.get("name")), 2, "Repository name"),
            _check("baseurl_fixed", _url_matches(data.get("baseurl"), self.correct_url), 4, "Correct Base URL"),
            _check("repo_enabled", enabled and valid_key, 3, "Enabled and correct GPG verification"),
            _check("repo_visible", visible, 4, error or "Exact repository ID visible in DNF"),
        ])


@TaskRegistry.register("repos")
class AddThirdPartyRepoTask(_RepoTask):
    def __init__(self):
        super().__init__("repo_thirdparty_001", "repos", "medium", 10)
        self.requires_persistence = True

    def generate(self, **params):
        config = _config(params, "thirdparty", third_party=True)
        self.repo_id, self.repo_name, self.base_url, self.gpg_key_url = (
            config[k] for k in ("repo_id", "repo_name", "base_url", "gpg_key_url"))
        self.gpgcheck = config.get("gpgcheck", 1)
        self.params = {"config": config}
        self.description = (f"Add a third-party repository with ID {self.repo_id}.\n"
                            f"  - Name: {self.repo_name}\n  - URL: {self.base_url}\n"
                            f"  - enabled=1, gpgcheck={self.gpgcheck}, gpgkey={self.gpg_key_url}\n"
                            f"  - Create {REPO_DIR}/{self.repo_id}.repo")
        self.hints = ["Use the exact requested ID and configure the GPG key.",
                      "Verify with dnf repolist."]
        return self

    def validate(self):
        section = self._section()
        data = section or {}
        configured = data.get("name") == self.repo_name and _url_matches(data.get("baseurl"), self.base_url) and _enabled(section) and _gpg(section, self.gpgcheck) and (not self.gpgcheck or _url_matches(data.get("gpgkey"), self.gpg_key_url))
        visible, error = _visibility([self.repo_id]) if configured else (False, "")
        return _result(self, [
            _check("repo_file_exists", section is not None and data.get("name") == self.repo_name, 2, "Exact ID and name"),
            _check("baseurl_correct", _url_matches(data.get("baseurl"), self.base_url), 3, "Expected Base URL"),
            _check("repo_enabled", _enabled(section) and visible, 2, error or "Enabled and exact ID visible in DNF"),
            _check("gpg_configured", _gpg(section, self.gpgcheck) and
                   (not self.gpgcheck or _url_matches(data.get("gpgkey"), self.gpg_key_url)), 3, "Correct GPG settings"),
        ])
