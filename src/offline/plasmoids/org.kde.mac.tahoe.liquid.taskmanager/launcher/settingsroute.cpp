// SPDX-License-Identifier: GPL-3.0-or-later
#include "settingsroute.h"

#include <QDBusConnection>
#include <QDBusMessage>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QProcess>
#include <QVariant>

namespace {
void reportFailure(const QString &error)
{
    qWarning() << "Could not open System Settings:" << error;
    auto message = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.Notifications"),
        QStringLiteral("/org/freedesktop/Notifications"), QStringLiteral("org.freedesktop.Notifications"),
        QStringLiteral("Notify"));
    message.setArguments({QStringLiteral("Plasma"), 0u, QStringLiteral("preferences-system"),
        QStringLiteral("System Settings"), error.toHtmlEscaped(), QStringList(), QVariantMap(), -1});
    QDBusConnection::sessionBus().send(message);
}
}

void SettingsRoute::open(const QString &section, int widgetId)
{
    QStringList arguments;
    if (!section.isEmpty()) {
        arguments << QStringLiteral("--section=") + section;
    }
    if (widgetId > 0) {
        arguments << QStringLiteral("--widget=") + QString::number(widgetId);
    }
    // Both project editions install this shortcut. If it disappears, the
    // recorded source still identifies the installed edition.
    const auto shortcut = QDir::home().filePath(QStringLiteral(".local/bin/mac-tahoe-settings"));
    const auto state = qEnvironmentVariable("XDG_STATE_HOME");
    QFile record((QDir::isAbsolutePath(state) ? state : QDir::home().filePath(QStringLiteral(".local/state")))
        + QStringLiteral("/mac-tahoe-liquid-kde/settings-source"));
    QString program;
    if (QFileInfo(shortcut).isExecutable() && QFileInfo(shortcut).isFile()) {
        program = shortcut;
    } else if (record.open(QIODevice::ReadOnly)) {
        auto line = record.readLine();
        if (line.endsWith('\n')) {
            line.chop(1);
        }
        const auto source = QFile::decodeName(line);
        if (QDir::isAbsolutePath(source)) {
            program = QDir(source).filePath(QStringLiteral("installer"));
            arguments.prepend(QStringLiteral("--mode=settings"));
        }
    }

    // Run the applications asynchronously so an executable that starts and
    // immediately exits with an error also triggers the fallback.
    const auto launch = [this](const QString &command, const QStringList &args, auto failed) {
        auto *process = new QProcess(this);
        process->setProcessChannelMode(QProcess::ForwardedErrorChannel);
        process->setStandardOutputFile(QProcess::nullDevice());
        connect(process, &QProcess::errorOccurred, process, [process, failed](QProcess::ProcessError error) {
            if (error == QProcess::FailedToStart) {
                failed(process->program() + QStringLiteral(": ") + process->errorString());
                process->deleteLater();
            }
        });
        connect(process, &QProcess::finished, process, [process, failed](int code, QProcess::ExitStatus status) {
            if (code || status != QProcess::NormalExit) {
                failed(process->program() + QStringLiteral(" (%1)").arg(code));
            }
            process->deleteLater();
        });
        process->start(command, args);
    };
    const auto system = [launch](const QString &) {
        launch(QStringLiteral("systemsettings"), {}, reportFailure);
    };
    if (program.isEmpty()) {
        system({});
    } else {
        launch(program, arguments, system);
    }
}
