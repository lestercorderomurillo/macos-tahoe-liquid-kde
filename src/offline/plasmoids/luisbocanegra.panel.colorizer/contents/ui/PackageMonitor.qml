// SPDX-License-Identifier: GPL-3.0-only
import Qt.labs.folderlistmodel

// Installers swap the whole package directory. Watch its parent so the
// watch survives upgrades and rollbacks.
FolderListModel {
    folder: Qt.resolvedUrl("../../../")
    showFiles: false
    showDirs: true
}
