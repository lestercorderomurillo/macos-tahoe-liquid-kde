// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <KService>

class QMenu;

void populateRecentFiles(QMenu *menu, const KService::Ptr &service, const QString &appId, const QString &activity);
