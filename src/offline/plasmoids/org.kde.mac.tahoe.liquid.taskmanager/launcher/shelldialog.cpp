// SPDX-License-Identifier: GPL-3.0-or-later
#include "shelldialog.h"

#include <KWindowSystem>
#include <KX11Extras>
#include <PlasmaQuick/PlasmaShellWaylandIntegration>

void ShellDialog::prepare(QWindow *window)
{
    if (!window)
        return;

    if (KWindowSystem::isPlatformWayland()) {
        // A Plasma shell surface skips the taskbar. Keep the dialog interactive.
        PlasmaShellWaylandIntegration::get(window)->setTakesFocus(true);
    } else if (KWindowSystem::isPlatformX11()) {
        KX11Extras::setState(window->winId(), NET::SkipTaskbar);
    }
}
