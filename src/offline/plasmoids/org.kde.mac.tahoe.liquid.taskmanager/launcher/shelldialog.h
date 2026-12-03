// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QWindow>
#include <qqmlregistration.h>

class ShellDialog : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    QML_SINGLETON

public:
    using QObject::QObject;
    Q_INVOKABLE void prepare(QWindow *window);
};
