// SPDX-License-Identifier: GPL-2.0-or-later
#include "shellmenu.h"
#include "../org.kde.mac.tahoe.liquid.taskmanager/launcher/backdropgeometry.h"
#include <KConfigGroup>
#include <KSharedConfig>
#include <QApplication>
#include <QDBusConnection>
#include <QPainter>
#include <QPaintEvent>
#include <QWindow>
#include <algorithm>
#include <cmath>

// Obtain ink coverage from the installed style, including mnemonic underlines,
// combined glyphs, shortcut alignment and the selected row's font.
static QImage menuInk(const QMenu *menu, QStyleOptionMenuItem option, QVector<int> &peakRows)
{
    const qreal scale = menu->devicePixelRatioF();
    const QSize size(qCeil(option.rect.width() * scale), qCeil(option.rect.height() * scale));
    const auto paint = [&](QColor color) {
        QImage image(size, QImage::Format_ARGB32_Premultiplied);
        image.setDevicePixelRatio(scale);
        image.fill(Qt::transparent);
        for (auto role : {QPalette::Text, QPalette::WindowText, QPalette::ButtonText, QPalette::HighlightedText})
            option.palette.setColor(role, color);
        QPainter painter(&image);
        painter.translate(-option.rect.topLeft());
        menu->style()->drawControl(QStyle::CE_MenuItem, &option, &painter, menu);
        return image;
    };
    auto light = paint(Qt::white);
    const auto dark = paint(Qt::black);
    peakRows.fill(-1, size.width());
    QVector<uchar> peakCoverage(size.width(), 0);
    for (int y = 0; y < size.height(); ++y) {
        auto *dst = reinterpret_cast<QRgb *>(light.scanLine(y));
        const auto *src = reinterpret_cast<const QRgb *>(dark.constScanLine(y));
        for (int x = 0; x < size.width(); ++x) {
            const int coverage = qBound(0, qGray(dst[x]) - qGray(src[x]), 255);
            if (coverage > peakCoverage[x]) {
                peakCoverage[x] = coverage;
                peakRows[x] = y;
            }
            dst[x] = qRgba(coverage, coverage, coverage, coverage);
        }
    }
    return light;
}

ShellMenu::ShellMenu(QWidget *parent) : QMenu(parent)
{
    m_gradientTimer.setInterval(16);
    m_gradientTimer.setSingleShot(true);
    connect(&m_gradientTimer, &QTimer::timeout, this, [this] { update(); });
    connect(this, &QMenu::aboutToHide, this, [this] { m_gradients.clear(); m_gradientTimer.stop(); m_ink.reset(); });
    setProperty("_mttkde_shell_menu", true);
    connect(this, &QMenu::aboutToShow, this, &ShellMenu::reloadTinting);
    QDBusConnection::sessionBus().connect(QStringLiteral("org.kde.KWin"),
        QStringLiteral("/org/kde/MacTahoe/Glass"), QStringLiteral("org.kde.MacTahoe.Glass"),
        QStringLiteral("inkPixels"), this, SLOT(pixelReply(int,QRect,QString,QByteArray)));
    QDBusConnection::sessionBus().connect(QString(), QStringLiteral("/org/kde/MacTahoe/Glass"),
        QStringLiteral("org.kde.MacTahoe.Glass"), QStringLiteral("changed"), this, SLOT(reloadTinting()));
    QDBusConnection::sessionBus().connect(QStringLiteral("org.kde.KWin"),
        QStringLiteral("/org/kde/MacTahoe/Glass"), QStringLiteral("org.kde.MacTahoe.Glass"),
        QStringLiteral("controlBackdrop"), this, SLOT(updateBackdrop(int,QRect,QRect,QByteArray,QString)));
}

void ShellMenu::pixelReply(int pid, const QRect &frame, const QString &role, const QByteArray &data)
{
    if (m_pixels.receive(pid, frame, role, data)) update();
}

void ShellMenu::reloadTinting()
{
    const auto config = KSharedConfig::openConfig(QStringLiteral("kwinrc"));
    config->reparseConfiguration();
    const auto group = config->group(QStringLiteral("Effect-liquidglass"));
    m_dynamicTinting = group.readEntry("DynamicTinting", true);
    const auto saved = group.readEntry("AdaptiveContrastPreset", QByteArray());
    QJsonObject profiles;
    if (ContrastPreset::resolve(saved.isEmpty() ? ContrastPreset::empty() : QJsonDocument::fromJson(saved).object(), profiles).isEmpty())
        m_profile = profiles.value(QStringLiteral("menu.native")).toObject();
    if (!m_dynamicTinting) m_grid.clear();
    update();
}

void ShellMenu::updateBackdrop(int pid, const QRect &frame, const QRect &bounds, const QByteArray &grid, const QString &role)
{
    if (!m_dynamicTinting || !isVisible() || role != QLatin1String("mttkde-shell-menu") || pid != qApp->applicationPid()
        || !windowHandle() || (grid.size() != 8 * 8 * 3 && grid.size() != 64 * 64 * 3) || bounds.isEmpty()
        || !BackdropGeometry::sizeMatches(frame, *windowHandle())) return;
    const QPoint origin = mapToGlobal(QPoint());
    const int tolerance = BackdropGeometry::edgeTolerance(*windowHandle());
    if (qAbs(frame.x() - origin.x()) > tolerance || qAbs(frame.y() - origin.y()) > tolerance) return;
    m_bounds = bounds.translated(-frame.topLeft());
    m_sampledGeometry = QRect(origin, size());
    m_sampledScreen = screen();
    m_sampledScale = devicePixelRatioF();
    m_sampledPalette = palette().cacheKey();
    m_pixels.locate(frame, role);
    m_grid = grid;
    update();
}

void ShellMenu::paintEvent(QPaintEvent *event)
{
    if (!m_grid.isEmpty() && m_sampledGeometry == QRect(mapToGlobal(QPoint()), size())
        && m_sampledScreen && m_sampledScreen == screen() && m_sampledScale == devicePixelRatioF()
        && m_sampledPalette == palette().cacheKey()) {
        // Composite the style's actual menu panel over KWin's backdrop. It
        // includes the installed theme's fill and any saved opacity changes.
        const int side = m_grid.size() == 64 * 64 * 3 ? 64 : 8;
        QImage panel(side, side, QImage::Format_ARGB32_Premultiplied);
        panel.fill(Qt::transparent);
        QStyleOption option;
        option.initFrom(this);
        {
            QPainter painter(&panel);
            painter.scale(double(side) / width(), double(side) / height());
            style()->drawPrimitive(QStyle::PE_PanelMenu, &option, &painter, this);
        }
        const auto surfaceAt = [&](QPointF point) {
            // KWin samples cell centers. Interpolate between them so a label
            // straddling a coarse grid edge sees the same continuous backdrop.
            const double x = std::clamp((point.x() - m_bounds.x()) * side / m_bounds.width() - .5, 0., double(side - 1));
            const double y = std::clamp((point.y() - m_bounds.y()) * side / m_bounds.height() - .5, 0., double(side - 1));
            const int col = int(x), row = int(y);
            const auto *rgb = reinterpret_cast<const uchar *>(m_grid.constData());
            const auto channel = [&](int c) {
                const auto at = [&](int i, int j) { return rgb[(std::min(j, side - 1) * side + std::min(i, side - 1)) * 3 + c]; };
                return qRound(std::lerp(std::lerp(at(col, row), at(col + 1, row), x - col),
                                        std::lerp(at(col, row + 1), at(col + 1, row + 1), x - col), y - row));
            };
            const auto fill = panel.pixelColor(qBound(0, int(point.x() * side / width()), side - 1),
                                               qBound(0, int(point.y() * side / height()), side - 1));
            return GlassInk::composite(QColor(channel(0), channel(1), channel(2)), fill);
        };
        // Paint the style's selected material over the panel before sampling it.
        if (auto *active = activeAction()) {
            QStyleOptionMenuItem selected;
            QMenu::initStyleOption(&selected, active);
            selected.rect = actionGeometry(active);
            selected.text.clear();
            selected.icon = {};
            selected.checked = false;
            QPainter painter(&panel);
            painter.scale(double(side) / width(), double(side) / height());
            style()->drawControl(QStyle::CE_MenuItem, &selected, &painter, this);
        }
        m_actionSamples.clear();
        m_letterImages.clear();
        for (auto *action : actions()) {
            const QRect row = actionGeometry(action);
            if (row.isEmpty() || action->isSeparator()) continue;
            const QString label = action->text().section(QLatin1Char('\t'), 0, 0);
            const int textWidth = std::min(row.width(), fontMetrics().horizontalAdvance(label));
            const int inset = style()->pixelMetric(QStyle::PM_SmallIconSize) + 8;
            const QRect text = style()->visualRect(layoutDirection(), row,
                QRect(row.left() + inset, row.top(), textWidth, row.height()));
            const auto scope = m_profile.value(QStringLiteral("scope")).toString();
            const auto bounds = scope == QLatin1String("component") ? rect() : scope == QLatin1String("line") ? text : row;
            GlassInk::Samples samples;
            GlassInk::zonePoints(bounds, m_profile.value(QStringLiteral("sampleCount")).toInt(15),
                [&](QPointF point) { samples.add(surfaceAt(point)); });
            m_actionSamples.insert(action, samples);
            if (scope != QLatin1String("letter")) continue;
            QStyleOptionMenuItem item;
            QMenu::initStyleOption(&item, action);
            item.rect = row;
            QVector<int> peak;
            QImage ink = menuInk(this, item, peak);
            const qreal scale = ink.devicePixelRatio();
            const auto role = item.state.testFlag(QStyle::State_Selected) ? QPalette::HighlightedText : QPalette::Text;
            const QColor base = item.palette.color(role);
            // Qt has already shaped the label. Separate its painted clusters at
            // empty columns; a ligature or joined stroke retains continuous ink.
            int count = 0;
            QList<qreal> centers;
            QList<QColor> targets;
            for (int x = 0; x < ink.width();) {
                if (peak[x] < 0) { ++x; continue; }
                const int first = x;
                while (x < ink.width() && peak[x] >= 0) ++x;
                const int center = (first + x - 1) / 2;
                const auto point = QPointF(row.topLeft()) + QPointF((center + .5) / scale, (peak[center] + .5) / scale);
                auto pixel = m_pixels.at(point);
                GlassInk::Samples sample;
                if (pixel.isValid()) {
                    const auto local = panel.pixelColor(qBound(0, int(point.x() * side / width()), side - 1),
                                                       qBound(0, int(point.y() * side / height()), side - 1));
                    sample.add(GlassInk::composite(pixel, local));
                } else sample.add(surfaceAt(point));
                centers.append((center + .5) / scale);
                targets.append(menuInkTone(sample, base, action, 3 + count++));
            }
            if (count) {
                auto &track = m_gradients[action];
                track.setTarget(GlassInk::smoothGlyphColors(targets), ContrastPreset::settings(m_profile).mode != GlassInk::Correction::Flip);
                QPainter painter(&ink);
                painter.setCompositionMode(QPainter::CompositionMode_SourceIn);
                painter.fillRect(QRect(QPoint(), row.size()), track.brush(row.width(), centers));
                painter.end();
                m_letterImages.insert(action, ink);
                if (track.animating() && !m_gradientTimer.isActive()) m_gradientTimer.start();
            }
        }
        m_paintingSampledMenu = true;
    }
    QMenu::paintEvent(event);
    if (m_paintingSampledMenu && !m_letterImages.isEmpty()) {
        QPainter painter(this);
        painter.setClipRegion(event->region());
        for (auto it = m_letterImages.cbegin(); it != m_letterImages.cend(); ++it)
            painter.drawImage(actionGeometry(it.key()).topLeft(), it.value());
    }
    m_paintingSampledMenu = false;
}

void ShellMenu::initStyleOption(QStyleOptionMenuItem *option, const QAction *action) const
{
    QMenu::initStyleOption(option, action);
    if (!m_dynamicTinting || !m_paintingSampledMenu) return;
    if (m_letterImages.contains(const_cast<QAction *>(action))) {
        option->text.clear();
        return;
    }
    const auto role = option->state.testFlag(QStyle::State_Selected) ? QPalette::HighlightedText : QPalette::Text;
    for (auto group : {QPalette::Active, QPalette::Inactive, QPalette::Disabled}) {
        const QColor base = option->palette.color(group, role);
        option->palette.setColor(group, role, menuInkTone(m_actionSamples.value(action), base, action, int(group)));
    }
}

QColor ShellMenu::menuInkTone(const GlassInk::Samples &samples, QColor base, const QAction *action, int run) const
{
    const auto settings = ContrastPreset::settings(m_profile);
    const auto target = m_history.tone(samples, base, settings, action, run);
    return settings.mode == GlassInk::Correction::Flip ? m_ink.color(action, base, target, true, run) : target;
}
