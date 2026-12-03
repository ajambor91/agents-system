from enum import Enum


class LabelStatus(str, Enum):
    """Ownership of an existing Docker resource, decided by its labels."""
    MANAGED = "managed"    # our label and the hash of the current definition
    DRIFTED = "drifted"    # our label, but the compose definition changed
    FOREIGN = "foreign"    # missing or someone else's label: report, never touch
