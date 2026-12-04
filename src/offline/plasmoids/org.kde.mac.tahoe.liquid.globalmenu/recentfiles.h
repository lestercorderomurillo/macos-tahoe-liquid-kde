// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <KService>

class QMenu;
class QThreadPool;

void populateRecentFiles(QThreadPool &pool, QMenu *menu, const KService::Ptr &service, const QString &appId, const QString &activity);

namespace TaskManager { class TasksModel; }
void populateRecentItems(QThreadPool &pool, QMenu *menu, TaskManager::TasksModel *tasks, const QString &activity);
