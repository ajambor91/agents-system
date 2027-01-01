from enum import Enum


class InstallerMode(str, Enum):
    INSTALL = "install"
    ROLLBACK = "rollback"
    UNINSTALL = "uninstall"
    REINSTALL = "reinstall"
    RECONFIGURE = "reconfigure"
    DEPLOY = "deploy"
    BACKUP = "backup"
    RESTORE = "restore"
