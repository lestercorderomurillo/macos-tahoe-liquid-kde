// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Lester Cordero Murillo
#include "../plasmoids/org.kde.mac.tahoe.liquid.taskmanager/launcher/glassink.h"
#include <QApplication>
#include <QMenu>
#include <QPainter>
#include <QPainterPath>
#include <QProxyStyle>
#include <QSettings>
#include <QStandardPaths>
#include <QStyleFactory>
#include <QStyleOption>
#include <QStylePlugin>
#include <QWindow>
#include <KWindowEffects>
#include <cmath>

namespace {
// Fit to the outer contours of the real 2x macOS 26/27 Finder menus.
// Keep the corner extent independent of the 5px content inset.
QPainterPath contour(const QRectF &rect)
{
    const qreal r = qMin(qreal(17), qMin(rect.width(), rect.height()) / 2);
    QPainterPath path;
    for (int corner = 0; corner < 4; ++corner) {
        const QPointF center(corner == 0 || corner == 1 ? rect.right()-r : rect.left()+r,
                             corner == 0 || corner == 3 ? rect.top()+r : rect.bottom()-r);
        for (int i = 0; i <= 64; ++i) {
            const qreal a = (-90 + corner*90 + i*90.0/64) * M_PI/180;
            const auto power = [](qreal x) { return std::copysign(std::pow(std::abs(x), 2.0/3.1), x); };
            const QPointF p = center + QPointF(r*power(std::cos(a)), r*power(std::sin(a)));
            if (corner == 0 && i == 0) path.moveTo(p); else path.lineTo(p);
        }
    }
    path.closeSubpath();
    return path;
}

// The pale material can be bright even over a dark desktop. Reserve the
// stronger correction for light coming through the glass from behind it.
QColor menuSurfaceTint(QColor backdrop, QColor fill, double target, double maximum)
{
    const QColor surface = GlassInk::composite(backdrop, fill);
    const double baseLimit = 1. - target;
    // White ink has 4.5:1 contrast at this background luminance.
    const double readingLimit = GlassInk::lightnessFromLuminance(1.05 / 4.5 - .05);
    const double bright = std::clamp((GlassInk::lightness(backdrop) - baseLimit) / target, 0., 1.);
    const double blend = bright * bright * (3. - 2. * bright);
    const double limit = baseLimit - blend * std::max(0., baseLimit - readingLimit);
    if (GlassInk::lightness(surface) <= limit) return Qt::transparent;

    // Use only enough black alpha to reach the local limit, within the preset.
    int low = 0, high = qRound(maximum * 255.);
    while (low < high) {
        const int alpha = (low + high) / 2;
        if (GlassInk::lightness(GlassInk::composite(surface, QColor(0, 0, 0, alpha))) > limit)
            low = alpha + 1;
        else
            high = alpha;
    }
    return QColor(0, 0, 0, low);
}

class MenuStyle final : public QProxyStyle {
public:
    explicit MenuStyle(QStyle *base) : QProxyStyle(base) {}
    bool themed(const QWidget *widget) const {
        if (!qobject_cast<const QMenu *>(widget) || widget->testAttribute(Qt::WA_StyleSheetTarget)) return false;
        const auto config = QStandardPaths::writableLocation(QStandardPaths::ConfigLocation);
        QSettings settings(config + "/Kvantum/kvantum.kvconfig", QSettings::IniFormat);
        return settings.value("theme").toString().startsWith("mac-tahoe-liquid-kde");
    }
    int pixelMetric(PixelMetric metric, const QStyleOption *option, const QWidget *widget) const override {
        const int value = QProxyStyle::pixelMetric(metric, option, widget);
        if ((metric == PM_MenuHMargin || metric == PM_MenuVMargin) && themed(widget))
            return qMax(0, value - 4); // bundled frame 9px -> reference content inset 5px
        return value;
    }
    void drawControl(ControlElement element, const QStyleOption *option,
                     QPainter *painter, const QWidget *widget) const override {
        const auto *row = qstyleoption_cast<const QStyleOptionMenuItem *>(option);
        if (element != CE_MenuItem || !row || !widget || !widget->property("_mttkde_shell_menu").toBool()
            || (row->menuItemType != QStyleOptionMenuItem::Normal && row->menuItemType != QStyleOptionMenuItem::DefaultItem
                && row->menuItemType != QStyleOptionMenuItem::SubMenu)) {
            QProxyStyle::drawControl(element, option, painter, widget);
            return;
        }
        // Kvantum's SVG theme supplies a literal label color and text shadow.
        // Keep its row, indicators and icon, then draw the label once using
        // the palette of this specific action.
        QStyleOptionMenuItem decoration(*row);
        decoration.text = QStringLiteral(" ");
        QProxyStyle::drawControl(element, &decoration, painter, widget);
        const int icon = pixelMetric(PM_SmallIconSize, row, widget);
        int leading = 9;
        if (row->menuHasCheckableItems || row->checkType != QStyleOptionMenuItem::NotCheckable)
            leading += qMin(icon, pixelMetric(PM_IndicatorWidth, row, widget)) + pixelMetric(PM_CheckBoxLabelSpacing, row, widget);
        if (row->maxIconWidth > 0 || !row->icon.isNull()) leading += icon + 6;
        const auto label = row->text.section('\t', 0, 0);
        const auto shortcut = row->text.section('\t', 1);
        const int trailing = 9 + (row->menuItemType == QStyleOptionMenuItem::SubMenu ? icon : 0);
        const int hintWidth = row->fontMetrics.horizontalAdvance(shortcut);
        const auto group = !row->state.testFlag(State_Enabled) ? QPalette::Disabled :
            row->state.testFlag(State_Active) ? QPalette::Active : QPalette::Inactive;
        const auto role = row->state.testFlag(State_Selected) ? QPalette::HighlightedText : QPalette::Text;
        QColor color = row->palette.color(group, role);
        painter->save();
        painter->setFont(row->font);
        painter->setPen(color);
        const auto labelRect = visualRect(row->direction, row->rect, row->rect.adjusted(leading, 0,
            -trailing - (shortcut.isEmpty() ? 0 : hintWidth + 8), 0));
        const int align = row->direction == Qt::RightToLeft ? Qt::AlignRight : Qt::AlignLeft;
        const int mnemonic = styleHint(SH_UnderlineShortcut, row, widget) ? Qt::TextShowMnemonic : Qt::TextHideMnemonic;
        painter->drawText(labelRect, align | Qt::AlignVCenter | mnemonic, label);
        if (!shortcut.isEmpty()) {
            color.setAlphaF(color.alphaF() * .8);
            painter->setPen(color);
            const auto hint = visualRect(row->direction, row->rect, row->rect.adjusted(row->rect.width() - trailing - hintWidth, 0, -trailing, 0));
            painter->drawText(hint, Qt::AlignCenter, shortcut);
        }
        painter->restore();
    }
    void drawPrimitive(PrimitiveElement element, const QStyleOption *option,
                       QPainter *painter, const QWidget *widget) const override {
        if (element != PE_PanelMenu || !themed(widget)) {
            QProxyStyle::drawPrimitive(element, option, painter, widget);
            return;
        }
        // Let Kvantum resolve the actual material, including edition, opacity,
        // compositing fallback and active light/dark profile. Sample its interior.
        QImage sample(1, 1, QImage::Format_ARGB32_Premultiplied);
        sample.fill(Qt::transparent);
        {
            QPainter probe(&sample);
            probe.translate(-option->rect.center());
            baseStyle()->drawPrimitive(element, option, &probe, widget);
        }
        const bool translucent = widget->testAttribute(Qt::WA_TranslucentBackground);
        const int margin = baseStyle()->pixelMetric(PM_MenuHMargin, option, widget);
        const qreal shadow = translucent ? qMax(0, margin - 9) : 0;
        const QRectF surface = QRectF(option->rect).adjusted(shadow, shadow, -shadow, -shadow);
        // Hover and contrast updates repaint the same menu geometry. Keep one
        // outline set per style instance while resolving material colors live.
        if (surface != m_surface || shadow != m_shadow) {
            m_shape = contour(surface);
            m_rim = m_shape.subtracted(contour(surface.adjusted(.75, .75, -.75, -.75)));
            m_shadowRings.clear();
            for (int i = int(shadow); i > 0; --i) {
                m_shadowRings.append(contour(surface.adjusted(-i, -i, i, i)).subtracted(m_shape));
            }
            m_surface = surface;
            m_shadow = shadow;
        }
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing);
        painter->setCompositionMode(QPainter::CompositionMode_Source);
        painter->fillRect(option->rect, Qt::transparent);
        painter->setCompositionMode(QPainter::CompositionMode_SourceOver);
        for (const auto &ring : m_shadowRings)
            painter->fillPath(ring, QColor(0, 0, 0, 8));
        QColor fill = sample.pixelColor(0, 0);
        if (widget->property("_mttkde_shell_menu").toBool()
            && option->palette.color(QPalette::Window).lightnessF() <= .5) {
            // Keep the dark menu's existing material. Light menus already
            // carry their configured white fill in the Kvantum surface.
            QPainter overlay(&sample);
            overlay.fillRect(sample.rect(), QColor(0, 0, 0, 25));
            overlay.end();
            fill = sample.pixelColor(0, 0);
        }
        painter->fillPath(m_shape, fill);
        const auto backdrop = widget->property("_mttkde_menu_samples").value<QImage>();
        const double target = widget->property("_mttkde_menu_target").toDouble();
        if (!backdrop.isNull() && target > 0
            && widget->property("_mttkde_menu_frame").toRect() == QRect(widget->mapToGlobal(QPoint()), widget->size())) {
            const double maximum = widget->property("_mttkde_menu_maximum").toDouble();
            if (backdrop.cacheKey() != m_backdropKey || target != m_target || maximum != m_maximum || fill != m_fill) {
                m_tint = QImage(backdrop.size(), QImage::Format_ARGB32_Premultiplied);
                for (int y = 0; y < backdrop.height(); ++y) {
                    for (int x = 0; x < backdrop.width(); ++x) {
                        m_tint.setPixelColor(x, y, menuSurfaceTint(backdrop.pixelColor(x, y), fill, target, maximum));
                    }
                }
                m_backdropKey = backdrop.cacheKey();
                m_target = target;
                m_maximum = maximum;
                m_fill = fill;
            }
            painter->save();
            painter->setClipPath(m_shape, Qt::IntersectClip);
            painter->setRenderHint(QPainter::SmoothPixmapTransform);
            painter->drawImage(widget->property("_mttkde_menu_bounds").toRect(), m_tint);
            painter->restore();
        }
        QLinearGradient rim(surface.topLeft(), surface.bottomLeft());
        rim.setColorAt(0.0, QColor(150, 150, 150, 134));
        rim.setColorAt(0.55, QColor(116, 116, 116, 126));
        rim.setColorAt(1.0, QColor(135, 135, 135, 148));
        painter->fillPath(m_rim, rim);
        painter->restore();
        if (translucent && widget->windowHandle())
            KWindowEffects::enableBlurBehind(widget->windowHandle(), true, QRegion(m_shape.toFillPolygon().toPolygon()));
    }
private:
    mutable qint64 m_backdropKey = 0;
    mutable double m_target = 0, m_maximum = 0;
    mutable QColor m_fill;
    mutable QImage m_tint;
    mutable QRectF m_surface;
    mutable qreal m_shadow = -1;
    mutable QPainterPath m_shape, m_rim;
    mutable QList<QPainterPath> m_shadowRings;
};
}

class MenuStylePlugin final : public QStylePlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.qt-project.Qt.QStyleFactoryInterface" FILE "menu_style.json")
public:
    QStyle *create(const QString &key) override {
        if (key.compare("MacTahoe", Qt::CaseInsensitive) != 0
            && key.compare("MacTahoeLight", Qt::CaseInsensitive) != 0
            && key.compare("MacTahoeDark", Qt::CaseInsensitive) != 0) return nullptr;
        auto *base = QStyleFactory::create("kvantum");
        return base ? new MenuStyle(base) : nullptr;
    }
};
#include "menu_style.moc"
