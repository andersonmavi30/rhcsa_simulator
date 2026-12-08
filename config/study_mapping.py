"""
Study map for RHCSA EX200 v10/v9.

Contains:
- Sander van Vugt chapter titles
- Objective-to-chapter relationships
- Simulator category-to-chapter relationships
"""

from collections.abc import Iterable


SANDER_CHAPTERS = {
    1: "Installing RHEL",
    2: "Essential Tools",
    3: "Essential File Management Tools",
    4: "Working with Text Files",
    5: "Connecting to RHEL",
    6: "User and Group Management",
    7: "Permissions Management",
    8: "Configuring Networking",
    9: "Managing Software",
    10: "Managing Processes",
    11: "Working with Systemd",
    12: "Scheduling Tasks",
    13: "Configuring Logging",
    14: "Managing Storage",
    15: "Managing Logical Volumes",
    16: "Basic Kernel Management",
    17: "Managing and Understanding Boot Procedure",
    18: "Essential Troubleshooting Skills",
    19: "Bash Shell Scripting",
    20: "Configuring SSH",
    21: "Apache HTTP Services",
    22: "Managing SELinux",
    23: "Configuring a Firewall",
    24: "Accessing Network Storage",
    25: "Configuring Time Services",
    26: "Final Preparation",
    27: "Theoretical Pre-Assessment Exam",
}


PRACTICAL_SANDER_CHAPTERS = frozenset(range(2, 26))


OBJECTIVE_TO_SANDER_CHAPTERS = {
    "shell_access": (2,),
    "io_redirection": (2,),
    "system_documentation": (2,),
    "grep_and_regex": (4,),
    "remote_ssh_access": (5,),
    "switch_users_and_targets": (5,),
    "normal_reboot_shutdown": (5,),
    "secure_file_transfer": (5,),
    "users_and_groups": (6,),
    "password_aging": (6,),
    "sudo_access": (6,),
    "ugo_rwx_permissions": (7,),
    "default_file_permissions": (7,),
    "permission_diagnosis": (7,),
    "network_configuration": (8,),
    "hostname_and_dns": (8,),
    "network_services": (8,),
    "package_management": (9,),
    "repository_management": (9,),
    "rpm_queries": (9,),
    "process_management": (10,),
    "process_scheduling": (10,),
    "tuning_profiles": (10,),
    "systemd_services": (11,),
    "systemd_timers": (12,),
    "cron_and_at": (12,),
    "logging_and_journals": (13,),
    "persistent_journals": (13,),
    "partitions_and_filesystems": (14,),
    "persistent_mounts": (14,),
    "swap": (14,),
    "lvm": (15,),
    "boot_targets_and_bootloader": (17,),
    "boot_recovery": (18,),
    "troubleshooting": (18,),
    "bash_scripting": (19,),
    "ssh_key_authentication": (20,),
    "apache_http": (21,),
    "selinux_modes_contexts": (22,),
    "selinux_ports_booleans": (22,),
    "firewall_configuration": (23,),
    "nfs_and_autofs": (24,),
    "time_services": (25,),
}


CATEGORY_TO_SANDER_CHAPTERS = {
    "essential_tools": (2, 3, 4),
    "filesystems": (3, 14),
    "networking": (8,),
    "users_groups": (6,),
    "permissions": (7,),
    "packages": (9,),
    "repos": (9,),
    "flatpak": (9,),
    "processes": (10,),
    "services": (11, 21),
    "scheduling": (12,),
    "systemd_timers": (12,),
    "journalctl": (13,),
    "partitioning": (14,),
    "swap": (14,),
    "lvm": (15,),
    "boot": (5, 17),
    "boot_recovery": (18,),
    "troubleshooting": (18,),
    "scripting": (19,),
    "ssh": (5, 20),
    "selinux": (22,),
    "firewall": (23,),
    "network_storage": (24,),
    "time_services": (25,),
    "containers": (),
}


OBJECTIVE_LABELS = {
    "shell_access": "Access the shell and use correct command syntax",
    "io_redirection": "Use input, output and error redirection",
    "system_documentation": "Use man, info and system documentation",
    "grep_and_regex": "Search text with grep and regular expressions",
    "remote_ssh_access": "Access remote systems with SSH",
    "switch_users_and_targets": "Log in and switch users",
    "normal_reboot_shutdown": "Reboot and shut down normally",
    "secure_file_transfer": "Transfer files securely",
    "users_and_groups": "Manage local users and groups",
    "password_aging": "Configure password aging",
    "sudo_access": "Configure privileged access",
    "ugo_rwx_permissions": "Manage standard ugo/rwx permissions",
    "default_file_permissions": "Configure default permissions",
    "permission_diagnosis": "Diagnose permission problems",
    "network_configuration": "Configure IPv4 and IPv6 networking",
    "hostname_and_dns": "Configure hostname and name resolution",
    "network_services": "Configure network services",
    "package_management": "Install and update software",
    "repository_management": "Configure software repositories",
    "rpm_queries": "Query and verify RPM packages",
    "process_management": "Manage and terminate processes",
    "process_scheduling": "Adjust process scheduling",
    "tuning_profiles": "Manage tuning profiles",
    "systemd_services": "Manage systemd services",
    "systemd_timers": "Configure systemd timers",
    "cron_and_at": "Schedule cron and at jobs",
    "logging_and_journals": "Read and analyze logs and journals",
    "persistent_journals": "Preserve journals across reboots",
    "partitions_and_filesystems": "Manage partitions and filesystems",
    "persistent_mounts": "Configure persistent mounts",
    "swap": "Configure swap",
    "lvm": "Manage PVs, VGs and LVs",
    "boot_targets_and_bootloader": "Manage boot targets and bootloader settings",
    "boot_recovery": "Recover and troubleshoot boot",
    "troubleshooting": "Troubleshoot common system problems",
    "bash_scripting": "Write basic Bash scripts",
    "ssh_key_authentication": "Configure SSH key authentication",
    "apache_http": "Configure Apache HTTP services",
    "selinux_modes_contexts": "Manage SELinux modes and contexts",
    "selinux_ports_booleans": "Manage SELinux ports and booleans",
    "firewall_configuration": "Configure firewalld",
    "nfs_and_autofs": "Configure NFS and autofs",
    "time_services": "Configure time services",
    "manage_containers": "Manage containers",
}


CATEGORY_TO_OBJECTIVES = {
    "essential_tools": (
        "shell_access",
        "io_redirection",
        "system_documentation",
        "grep_and_regex",
    ),
    "filesystems": ("partitions_and_filesystems", "persistent_mounts"),
    "networking": (
        "network_configuration",
        "hostname_and_dns",
        "network_services",
    ),
    "users_groups": ("users_and_groups", "password_aging", "sudo_access"),
    "permissions": (
        "ugo_rwx_permissions",
        "default_file_permissions",
        "permission_diagnosis",
    ),
    "packages": ("package_management", "rpm_queries"),
    "repos": ("repository_management",),
    "flatpak": ("package_management",),
    "processes": (
        "process_management",
        "process_scheduling",
        "tuning_profiles",
    ),
    "services": ("systemd_services", "apache_http"),
    "scheduling": ("cron_and_at",),
    "systemd_timers": ("systemd_timers",),
    "journalctl": ("logging_and_journals", "persistent_journals"),
    "partitioning": ("partitions_and_filesystems", "persistent_mounts"),
    "swap": ("swap",),
    "lvm": ("lvm",),
    "boot": ("normal_reboot_shutdown", "boot_targets_and_bootloader"),
    "boot_recovery": ("boot_recovery",),
    "troubleshooting": ("troubleshooting",),
    "scripting": ("bash_scripting",),
    "ssh": (
        "remote_ssh_access",
        "secure_file_transfer",
        "ssh_key_authentication",
    ),
    "selinux": ("selinux_modes_contexts", "selinux_ports_booleans"),
    "firewall": ("firewall_configuration",),
    "network_storage": ("nfs_and_autofs",),
    "time_services": ("time_services",),
    # RHEL 9 objective; containers are not part of the RHEL 10 exam scope.
    "containers": ("manage_containers",),
}


def normalize_chapters(chapters: Iterable[int] | None) -> frozenset[int]:
    """Return valid integer chapter numbers."""
    if chapters is None:
        return frozenset()

    normalized = set()

    for chapter in chapters:
        try:
            number = int(chapter)
        except (TypeError, ValueError):
            continue

        if number in SANDER_CHAPTERS:
            normalized.add(number)

    return frozenset(normalized)


def get_chapter_title(chapter: int) -> str | None:
    """Return a chapter title or None if unknown."""
    try:
        return SANDER_CHAPTERS.get(int(chapter))
    except (TypeError, ValueError):
        return None


def get_chapters_for_category(category: str) -> tuple[int, ...]:
    """Return chapters associated with a simulator category."""
    return tuple(CATEGORY_TO_SANDER_CHAPTERS.get(category, ()))


def get_objectives_for_category(category: str) -> tuple[str, ...]:
    """Return study objectives associated with a category."""
    return tuple(CATEGORY_TO_OBJECTIVES.get(category, ()))


def get_chapters_for_objective(objective: str) -> tuple[int, ...]:
    """Return chapters associated with an objective."""
    return tuple(OBJECTIVE_TO_SANDER_CHAPTERS.get(objective, ()))


def get_categories_for_chapters(
    chapters: Iterable[int] | None,
) -> tuple[str, ...]:
    """Return categories intersecting the studied chapters."""
    studied = normalize_chapters(chapters)

    if not studied:
        return ()

    categories = []

    for category, category_chapters in CATEGORY_TO_SANDER_CHAPTERS.items():
        if studied.intersection(category_chapters):
            categories.append(category)

    return tuple(sorted(categories))


def category_is_unlocked(
    category: str,
    studied_chapters: Iterable[int] | None,
) -> bool:
    """Return whether a category is available progressively."""
    mapped = set(get_chapters_for_category(category))
    studied = normalize_chapters(studied_chapters)

    return bool(mapped.intersection(studied))


def get_study_metadata(category: str) -> dict:
    """Return serializable study metadata for a category."""
    chapters = get_chapters_for_category(category)
    objectives = get_objectives_for_category(category)

    return {
        "category": category,
        "sander_chapters": list(chapters),
        "sander_chapter_titles": [
            SANDER_CHAPTERS[number]
            for number in chapters
        ],
        "study_objectives": list(objectives),
        "study_objective_labels": [
            OBJECTIVE_LABELS.get(objective, objective)
            for objective in objectives
        ],
        "progressive_exam_supported": bool(chapters),
    }
