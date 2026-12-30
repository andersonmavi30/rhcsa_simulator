"""SSH and SCP tasks, validated on the task's assigned execution target."""

import posixpath
import random
import shlex

from tasks.base import BaseTask
from tasks.registry import TaskRegistry
from core.validator import ValidationCheck, ValidationResult


def _check(name, passed, points, good, bad):
    return ValidationCheck(name, bool(passed), points if passed else 0,
                           good if passed else bad, max_points=points)


def _result(task, checks):
    # Partial points are useful feedback, but mandatory checks must all pass.
    return ValidationResult(task.id, all(c.passed for c in checks),
                            sum(c.points for c in checks), task.points, checks)


def _public_keys(text):
    """Extract public key algorithm/blob pairs, allowing authorized_keys options."""
    keys = set()
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            fields = shlex.split(line, comments=True)
        except ValueError:
            continue
        for i, field in enumerate(fields[:-1]):
            if field in ("ssh-rsa", "ssh-ed25519", "ssh-dss") or field.startswith(("ecdsa-", "sk-")):
                keys.add((field, fields[i + 1]))
                break
    return keys


def _home(user):
    return "/root" if user == "root" else f"/home/{user}"


def _read(task, path):
    result = task.safe_command(["cat", "--", path])
    return result.stdout if result.success else None


def _file_checks(task, source, dest, name, points, content_name, content_points):
    regular = task.safe_command(["test", "-f", dest]).success
    equal = regular and task.safe_command(["test", "-s", dest]).success and task.safe_command(
        ["cmp", "-s", "--", source, dest]).success
    return _result(task, [
        _check(name, regular, points, f"File exists at {dest}", f"No regular file at {dest}"),
        _check(content_name, equal, content_points, "Non-empty content matches the source",
               "Destination is empty, differs from source, or could not be verified"),
    ])


@TaskRegistry.register("ssh")
class GenerateSSHKeyTask(BaseTask):
    """Generate an SSH key pair without replacing the existing login key."""

    def __init__(self):
        super().__init__(id="ssh_keygen_001", category="ssh", difficulty="easy", points=8)
        self.key_type = self.key_path = self.user = None
        self.exam_tips = ["ssh-keygen creates a public/private key pair; keep existing login keys intact.",
                          "Use -t for the key type, -f for its location and -N for the passphrase."]
        # No backup/move of the user's real SSH key.
        self.has_setup = False

    def generate(self, **params):
        self.key_type = params.get("type", random.choice(["rsa", "ed25519"]))
        self.user = params.get("user", "root")
        self.key_path = params.get("key_path", f"{_home(self.user)}/.ssh/id_rhcsa_{self.key_type}_{random.randint(10000, 99999)}")
        self.description = (
            f"Generate an SSH key pair for {self.user}:\n"
            f"  - Key type: {self.key_type}\n  - Key location: {self.key_path}\n"
            "  - No passphrase; .ssh permissions 700; private key permissions 600\n"
            "  - Keep existing SSH login keys unchanged.")
        self.hints = [f"ssh-keygen -t {self.key_type} -f {self.key_path} -N ''",
                      "Use the dedicated key location, never overwrite your login key."]
        return self

    def resolve_target_resources(self):
        for path in (self.key_path, self.key_path + ".pub"):
            for flag in ("-e", "-L"):
                probe = self.safe_command(["test", flag, path])
                if probe.returncode != 1:
                    raise RuntimeError(f"Key path already exists or cannot be verified: {path}")
        return self

    def validate(self):
        private = self.safe_command(["test", "-f", self.key_path]).success
        mode = self.safe_command(["stat", "-c", "%a", self.key_path])
        directory = self.safe_command(["stat", "-c", "%a", posixpath.dirname(self.key_path)])
        owners = self.safe_command(["stat", "-c", "%U", self.key_path, self.key_path + ".pub"])
        permissions = (mode.success and mode.stdout.strip() == "600"
                       and directory.success and directory.stdout.strip() == "700"
                       and owners.success and owners.stdout.splitlines() == [self.user, self.user])
        # -y derives only the public key; -P '' refuses encrypted keys without prompting.
        derived = self.safe_command(["ssh-keygen", "-y", "-P", "", "-f", self.key_path]) if private else None
        public = _read(self, self.key_path + ".pub")
        expected_algorithm = {"rsa": "ssh-rsa", "ed25519": "ssh-ed25519"}.get(self.key_type)
        pairs = _public_keys(public or "")
        matched = bool(derived and derived.success and len(pairs) == 1
                       and pairs == _public_keys(derived.stdout)
                       and next(iter(pairs))[0] == expected_algorithm)
        return _result(self, [
            _check("private_key", private, 3, "Private key exists", "Private key missing"),
            _check("private_perms", permissions, 2, "Correct permissions and ownership",
                   "Incorrect key/directory permissions or ownership"),
            _check("public_key", matched, 3, "Matching public key and requested algorithm",
                   "Public key missing, wrong type, mismatched, or private key encrypted"),
        ])


@TaskRegistry.register("ssh")
class SSHAuthorizedKeysTask(BaseTask):
    """Configure SSH authorized_keys for a practice user."""

    def __init__(self):
        super().__init__(id="ssh_authkeys_001", category="ssh", difficulty="medium", points=10)
        self.user = self.source_key = None

    def generate(self, **params):
        self.user = params.get("user", "student")
        self.source_key = params.get("source", f"/tmp/rhcsa_auth_{random.randint(10000,99999)}.pub")
        self.ssh_dir = _home(self.user) + "/.ssh"
        self.auth_keys = self.ssh_dir + "/authorized_keys"
        self.description = (
            f"Configure SSH key-based authentication for {self.user}:\n"
            f"  - Create the practice user if missing (with a home directory).\n"
            f"  - Source public key: {self.source_key}\n"
            f"  - If absent, generate an Ed25519 practice key at {self.source_key.removesuffix('.pub')}.\n"
            f"  - Add the source key to {self.auth_keys}, preserving existing entries.\n"
            "  - .ssh mode 700, authorized_keys mode 600; both owned by the target user.")
        self.hints = [f"ssh-keygen -t ed25519 -f {self.source_key.removesuffix('.pub')} -N '' (only when absent)",
                      f"Add the public key to {self.auth_keys}; do not replace existing keys.",
                      f"chmod 700 {self.ssh_dir}; chmod 600 {self.auth_keys}"]
        return self

    def validate(self):
        directory = self.safe_command(["test", "-d", self.ssh_dir]).success
        source = _read(self, self.source_key)
        authorized = _read(self, self.auth_keys)
        source_keys = _public_keys(source or "")
        matches = bool(source_keys and source_keys <= _public_keys(authorized or ""))
        directory_mode = self.safe_command(["stat", "-c", "%a", self.ssh_dir])
        file_mode = self.safe_command(["stat", "-c", "%a", self.auth_keys])
        owners = self.safe_command(["stat", "-c", "%U", self.ssh_dir, self.auth_keys])
        perms = (directory_mode.success and directory_mode.stdout.strip() == "700"
                 and file_mode.success and file_mode.stdout.strip() == "600"
                 and owners.success and owners.stdout.splitlines() == [self.user, self.user])
        return _result(self, [
            _check("ssh_dir", directory, 2, ".ssh exists", ".ssh missing"),
            _check("auth_keys_exists", authorized is not None, 4, "authorized_keys exists", "authorized_keys missing"),
            _check("has_key", matches, 2, "Requested source key is authorized", "Requested source key missing"),
            _check("perms", perms, 2, "Correct permissions and ownership", "Incorrect permissions or ownership"),
        ])


def _alias_fields(text, alias):
    """Read directives inside the specific Host block, not unrelated blocks."""
    found = False
    fields = {}
    in_block = False
    for line in text.splitlines():
        try:
            parts = shlex.split(line, comments=True)
        except ValueError:
            return False, {}
        if not parts:
            continue
        if "=" in parts[0]:
            key, value = parts[0].split("=", 1)
            parts = [key, value] + parts[1:]
        key = parts[0].lower()
        values = parts[1:]
        if values and values[0] == "=":
            values = values[1:]
        if key == "host":
            in_block = alias.lower() in [v.lower() for v in values]
            found |= in_block
        elif key == "match":
            in_block = False
        elif in_block and key in ("hostname", "user") and len(values) == 1:
            fields.setdefault(key, values[0])
    return found, fields


@TaskRegistry.register("ssh")
class SSHClientConfigTask(BaseTask):
    """Configure an SSH alias in the candidate's own client config."""

    def __init__(self):
        super().__init__(id="ssh_config_001", category="ssh", difficulty="medium", points=8)
        self.host_alias = self.hostname = self.user = None

    def generate(self, **params):
        self.host_alias = params.get("alias", f"rhcsa-webserver-{random.randint(10000,99999)}")
        self.hostname = params.get("hostname", "localhost")
        self.user = params.get("user", "root")
        self.config_path = params.get("config_path", "/root/.ssh/config")
        self.description = (f"Create an SSH client configuration in {self.config_path}:\n"
                            f"  - Host alias: {self.host_alias}\n  - Hostname: {self.hostname}\n"
                            f"  - User: {self.user}\n  - Preserve existing Host blocks and use permissions 600.")
        self.hints = [f"Host {self.host_alias}\n    HostName {self.hostname}\n    User {self.user}",
                      f"chmod 600 {self.config_path}", f"Inspect: ssh -G {self.host_alias}"]
        return self

    def resolve_target_resources(self):
        if self.execution_target.is_remote:
            user = self.execution_target.user
            account = self.safe_command(["getent", "passwd", user])
            if not account.success or len(account.stdout.strip().split(":")) != 7:
                raise RuntimeError("Cannot resolve SSH client user's home on the target")
            home = account.stdout.strip().split(":")[5]
            old = self.config_path
            self.config_path = home + "/.ssh/config"
            self.description = self.description.replace(old, self.config_path)
            self.hints = [hint.replace(old, self.config_path) for hint in self.hints]
        return self

    def validate(self):
        config = _read(self, self.config_path)
        found, fields = _alias_fields(config or "", self.host_alias)
        mode = self.safe_command(["stat", "-c", "%a", self.config_path])
        complete = (fields.get("hostname", "").lower() == self.hostname.lower()
                    and fields.get("user") == self.user and mode.success and mode.stdout.strip() == "600")
        return _result(self, [
            _check("config_exists", config is not None, 3, "SSH client config exists", "SSH client config missing"),
            _check("host_entry", found, 3, "Requested Host alias exists", "Requested Host alias missing"),
            _check("config_complete", complete, 2, "Correct HostName, User and permissions",
                   "Alias has incorrect HostName, User or permissions"),
        ])


@TaskRegistry.register("ssh")
class SecureSSHDTask(BaseTask):
    """Inspect effective SSHD security settings without locking out VM1."""

    def __init__(self):
        super().__init__(id="ssh_sshd_001", category="ssh", difficulty="medium", points=12)
        self.disable_root = self.disable_password = None
        self.root_key_only = False
        self.requires_ssh_restore = True

    def generate(self, **params):
        self.disable_root = params.get("disable_root", True)
        self.disable_password = params.get("disable_password", False)
        self.root_key_only = False
        self._render()
        return self

    def _render(self):
        requirements = []
        if self.root_key_only:
            requirements.append("  - Preserve root public-key access for the VM1 controller; PermitRootLogin prohibit-password.")
        elif self.disable_root:
            requirements.append("  - Disable root login via SSH (PermitRootLogin no).")
        else:
            requirements.append("  - Keep SSH working.")
        if self.disable_password:
            requirements.append("  - Disable password authentication.")
        self.description = ("Secure SSH server:\n" + "\n".join(requirements)
                            + "\n  - Apply persistent sshd_config or drop-in changes."
                              "\n  - Check syntax and reload sshd; keep the controller's SSH session working.")
        self.hints = ["Inspect effective settings: sshd -T", "Validate syntax: sshd -t",
                      "Apply: systemctl reload sshd",
                      "Never disable the registered controller's access."]
        if self.root_key_only:
            self.hints.insert(0, "PermitRootLogin prohibit-password; PubkeyAuthentication yes")
        elif self.disable_root:
            self.hints.insert(0, "PermitRootLogin no")
        if self.disable_password:
            self.hints.insert(0, "PasswordAuthentication no")

    def resolve_target_resources(self):
        if self.execution_target.is_remote and self.execution_target.user == "root":
            # With root as control user, enforcing PermitRootLogin no would make
            # post-change SSH validation and cleanup impossible.
            self.root_key_only = True
            self.disable_password = True
            self._render()
        return self

    def validate(self):
        effective = self.safe_command(["sshd", "-T"])
        settings = {}
        if effective.success:
            for line in effective.stdout.lower().splitlines():
                parts = line.split(maxsplit=1)
                if len(parts) == 2:
                    settings[parts[0]] = parts[1]
        if self.root_key_only:
            root_ok = (settings.get("permitrootlogin") in ("prohibit-password", "without-password")
                       and settings.get("pubkeyauthentication") == "yes")
            root_message = "Root public-key access preserved; passwords prohibited"
        else:
            root_ok = effective.success and (not self.disable_root or settings.get("permitrootlogin") == "no")
            root_message = "Root login policy correct"
        password_ok = effective.success and (not self.disable_password or settings.get("passwordauthentication") == "no")
        service = self.safe_command(["systemctl", "is-active", "sshd"])
        return _result(self, [
            _check("root_disabled", root_ok, 6, root_message, "Required root login policy not verified"),
            _check("password_disabled", password_ok, 4, "Password authentication policy correct", "Required password policy not verified"),
            _check("sshd_running", service.success and service.stdout.strip() == "active", 2,
                   "SSHD service is running", "SSHD service is not running"),
        ])


@TaskRegistry.register("ssh")
class SecureFileTransferTask(BaseTask):
    """Transfer a file using scp, push direction."""

    def __init__(self):
        super().__init__(id="ssh_scp_001", category="ssh", difficulty="easy", points=8)
        self.src_file = self.dest_path = None
        self.exam_tips = ["scp source user@host:destination pushes a file.",
                          "scp user@host:source destination pulls it.",
                          "scp and sftp use SSH authentication."]

    def generate(self, **params):
        self.src_file = params.get("src", random.choice(["/etc/hostname", "/etc/os-release", "/etc/redhat-release"]))
        self.dest_path = params.get("dest", f"/tmp/scp_transfer_{random.randint(10000, 99999)}")
        self.description = (f"Securely transfer a file using scp (push direction):\n"
                            f"  1. Copy '{self.src_file}' to '{self.dest_path}' on localhost using scp.\n"
                            "  2. Verify the destination file is non-empty and matches the source.")
        self.hints = ["Ensure sshd and key-based authentication work on localhost.",
                      f"scp {self.src_file} root@localhost:{self.dest_path}",
                      f"Verify: cmp -s {self.src_file} {self.dest_path}"]
        return self

    def validate(self):
        return _file_checks(self, self.src_file, self.dest_path, "file_transferred", 5, "file_not_empty", 3)


@TaskRegistry.register("ssh")
class SCPDirectoryTransferTask(BaseTask):
    """Transfer a directory recursively using scp."""

    def __init__(self):
        super().__init__(id="ssh_scp_002", category="ssh", difficulty="medium", points=10)
        self.src_dir = self.dest_dir = None
        self.exam_tips = ["scp -r copies an entire tree recursively.",
                          "An existing destination directory can change the copied path."]

    def generate(self, **params):
        tag = random.randint(10000, 99999)
        self.src_dir = params.get("src", f"/tmp/scp_src_{tag}")
        self.dest_dir = params.get("dest", f"/tmp/scp_dst_{tag}")
        self.description = (f"Transfer a directory securely using scp:\n"
                            f"  1. Create '{self.src_dir}' with at least two files.\n"
                            f"  2. Copy it recursively to '{self.dest_dir}' on localhost.\n"
                            "  3. Verify the full destination tree matches the source.")
        self.hints = [f"mkdir -p {self.src_dir}; touch {self.src_dir}/file1.txt {self.src_dir}/file2.txt",
                      f"scp -r {self.src_dir} root@localhost:{self.dest_dir}",
                      f"diff -qr {self.src_dir} {self.dest_dir}"]
        return self

    def validate(self):
        exists = self.safe_command(["test", "-d", self.dest_dir]).success
        files = self.safe_command(["find", self.src_dir, "-type", "f", "-print"])
        matches = (exists and files.success and len(files.stdout.splitlines()) >= 2
                   and self.safe_command(["diff", "-qr", "--", self.src_dir, self.dest_dir]).success)
        return _result(self, [
            _check("dir_exists", exists, 5, "Destination directory exists", "Destination directory missing"),
            _check("dir_content", matches, 5, "At least two files; the recursive tree matches",
                   "Source has fewer than two files or destination tree differs"),
        ])


@TaskRegistry.register("ssh")
class SCPFromRemoteTask(BaseTask):
    """Retrieve a file using scp, pull direction."""

    def __init__(self):
        super().__init__(id="ssh_scp_003", category="ssh", difficulty="medium", points=10)
        self.remote_src = self.local_dest = None
        self.exam_tips = ["scp user@host:/remote/path /local/path pulls from the remote host.",
                          "sftp supports the get command for retrieval."]

    def generate(self, **params):
        self.remote_src = params.get("remote_src", random.choice(["/etc/hostname", "/etc/os-release"]))
        self.local_dest = params.get("local_dest", f"/tmp/remote_pull_{random.randint(10000, 99999)}")
        self.description = (f"Retrieve a file from a remote system using scp (pull direction):\n"
                            f"  1. Pull '{self.remote_src}' FROM localhost TO '{self.local_dest}'.\n"
                            "  2. Verify the retrieved file is non-empty and matches the source.")
        self.hints = [f"scp root@localhost:{self.remote_src} {self.local_dest}",
                      f"Verify: cmp -s {self.remote_src} {self.local_dest}"]
        return self

    def validate(self):
        return _file_checks(self, self.remote_src, self.local_dest, "file_retrieved", 6, "file_valid", 4)
