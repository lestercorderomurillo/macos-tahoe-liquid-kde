// SPDX-License-Identifier: GPL-2.0-or-later
#include "recentfiles.h"

#include <KConfigGroup>
#include <KIO/ApplicationLauncherJob>
#include <PlasmaActivities/Stats/ResultSet>
#include <PlasmaActivities/Stats/Terms>
#include <KSharedConfig>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QMenu>
#include <QStandardPaths>
#include <QXmlStreamReader>
#include <QtConcurrentRun>
#include <algorithm>

namespace {
constexpr int menuLimit = 10;

bool readableDocument(const QUrl &url)
{
    if (!url.isLocalFile() || !url.host().isEmpty() || !QDir::isAbsolutePath(url.toLocalFile()))
        return false;
    const QFileInfo file(url.toLocalFile());
    return file.isFile() && file.isReadable();
}

QHash<QUrl, QDateTime> xbelDocuments(const QStringList &names)
{
    QFile file(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation)
               + QStringLiteral("/recently-used.xbel"));
    if (!file.open(QIODevice::ReadOnly)) return {};

    QHash<QUrl, QDateTime> lastUsed;
    QUrl url;
    QDateTime modified;
    QXmlStreamReader xml(&file);
    while (!xml.atEnd()) {
        xml.readNext();
        if (xml.name() == QLatin1String("bookmark") && xml.isEndElement()) url.clear();
        if (!xml.isStartElement()) continue;
        const auto attrs = xml.attributes();
        if (xml.name() == QLatin1String("bookmark")) {
            url = QUrl::fromEncoded(attrs.value(QLatin1String("href")).toUtf8(), QUrl::StrictMode);
            modified = QDateTime::fromString(attrs.value(QLatin1String("modified")), Qt::ISODateWithMs);
        } else if (url.isLocalFile() && xml.name() == QLatin1String("application")
                   && xml.namespaceUri() == QLatin1String("http://www.freedesktop.org/standards/desktop-bookmarks")
                   && names.contains(attrs.value(QLatin1String("name")).toString(), Qt::CaseInsensitive)) {
            const auto stamp = QDateTime::fromString(attrs.value(QLatin1String("modified")), Qt::ISODateWithMs);
            auto &latest = lastUsed[url];
            latest = std::max(latest, stamp.isValid() ? stamp : modified);
        }
    }
    return xml.hasError() ? QHash<QUrl, QDateTime>() : lastUsed;
}

QList<QUrl> recentDocuments(const QStringList &names, const QString &agent, const QString &activity)
{
    auto lastUsed = xbelDocuments(names);
    if (!activity.isEmpty() && !agent.isEmpty() && !agent.startsWith(QLatin1Char(':'))) {
        using namespace KActivities::Stats;
        using namespace KActivities::Stats::Terms;
        const ResultSet results(UsedResources | RecentlyUsedFirst | Agent(agent) | Activity(activity)
                                | Type::files() | Limit(100));
        for (const auto &result : results) {
            const auto url = result.url();
            if (url.isLocalFile()) {
                auto &latest = lastUsed[url];
                latest = std::max(latest, QDateTime::fromSecsSinceEpoch(result.lastUpdate()));
            }
        }
    }
    auto urls = lastUsed.keys();
    std::sort(urls.begin(), urls.end(), [&lastUsed](const QUrl &a, const QUrl &b) {
        return lastUsed.value(a) == lastUsed.value(b) ? a < b : lastUsed.value(a) > lastUsed.value(b);
    });
    QList<QUrl> available;
    for (const auto &candidate : urls) {
        if (readableDocument(candidate)) available.append(candidate);
        if (available.size() == menuLimit) break;
    }
    return available;
}

void addDocument(QMenu *menu, const KService::Ptr &service, const QUrl &url)
{
    auto *action = menu->addAction(url.fileName().replace(QLatin1Char('&'), QStringLiteral("&&")));
    action->setData(url);
    action->setToolTip(url.toLocalFile());
    QObject::connect(action, &QAction::triggered, menu, [service, url] {
        if (!readableDocument(url)) return;
        auto *job = new KIO::ApplicationLauncherJob(service);
        job->setUrls({url});
        job->start();
    });
    menu->menuAction()->setEnabled(true);
}

} // namespace

void populateRecentFiles(QMenu *menu, const KService::Ptr &service, const QString &appId, const QString &activity)
{
    menu->menuAction()->setEnabled(false);
    if (!service) return;
    const auto scoring = KSharedConfig::openConfig(QStringLiteral("kactivitymanagerd-pluginsrc"))
        ->group(QStringLiteral("Plugin-org.kde.ActivityManager.Resources.Scoring"));
    const auto id = service->desktopEntryName();
    const int history = scoring.readEntry("what-to-remember", 0);
    if (history == 2) return;
    if (history == 1) {
        const bool allowList = scoring.readEntry("blocked-by-default", false);
        const auto list = scoring.readEntry(allowList ? "allowed-applications" : "blocked-applications", QStringList());
        if (list.contains(id) != allowList) return;
    }

    QStringList names{appId, id, service->storageId(), service->name(), service->untranslatedName()};
    names.removeAll(QString());
    QtConcurrent::run(recentDocuments, names, id, activity).then(menu, [menu, service](const QList<QUrl> &urls) {
        for (const auto &url : urls) addDocument(menu, service, url);
    });
}
