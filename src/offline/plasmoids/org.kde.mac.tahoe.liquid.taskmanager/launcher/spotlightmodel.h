// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QAbstractListModel>
#include <QFutureWatcher>
#include <QTimer>
#include <QUrl>
#include <qqmlregistration.h>

class SpotlightModel : public QAbstractListModel
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(QStringList filters READ filters NOTIFY resultsChanged)
    Q_PROPERTY(QString selectedFilter READ selectedFilter WRITE setSelectedFilter NOTIFY resultsChanged)
    Q_PROPERTY(QString calculation READ calculation NOTIFY resultsChanged)
public:
    enum Scope { Everywhere, Applications, Files, Actions };
    Q_ENUM(Scope)
    enum Kind { Application, File, DesktopAction, SystemAction, Calculator, Command, Web };
    struct Result {
        Kind kind;
        QString name, description, icon, id;
        QUrl url;
        QString action;
        int rank = 0;
    };

    explicit SpotlightModel(QObject *parent = nullptr);
    int rowCount(const QModelIndex &parent = {}) const override;
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    Q_INVOKABLE void search(const QString &text, Scope scope);
    Q_INVOKABLE bool activate(int row);
    Q_INVOKABLE QUrl fileAt(int row) const;
    QStringList filters() const { return m_filters; }
    QString selectedFilter() const { return m_filter; }
    QString calculation() const;
    void setSelectedFilter(const QString &filter);
Q_SIGNALS:
    void resultsChanged();

private:
    void startSearch();
    void replace(QList<Result> results);
    void applyFilter();
    QString filterFor(const Result &result) const;
    QList<Result> m_results, m_unfiltered;
    QStringList m_filters;
    QString m_filter;
    bool m_busy = false;
    QFutureWatcher<QList<Result>> m_worker;
    QTimer m_debounce;
    quint64 m_revision = 0, m_runningRevision = 0;
    QString m_text;
    Scope m_scope = Everywhere;
};
