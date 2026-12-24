"""Terminal HDMI sem navegador de uso geral. Executado como usuário dedicado."""
import sys
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import Gtk, WebKit2, GLib

URL = 'http://127.0.0.1:8091/'
window = Gtk.Window()
window.set_decorated(False)
window.set_default_size(*[getattr(window.get_screen(), 'get_'+dim)() for dim in ('width','height')])
window.move(0,0)
window.fullscreen()
view = WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
view.get_settings().set_enable_developer_extras(False)
view.get_settings().set_javascript_can_open_windows_automatically(False)
for event in ('key-press-event','key-release-event','delete-event'):
    window.connect(event, lambda *_: True)
for event in ('context-menu','key-press-event','button-press-event','scroll-event'):
    view.connect(event, lambda *_: True)


def policy(web, decision, kind):
    if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
        decision.ignore()
        return True
    if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
        if decision.get_navigation_action().get_request().get_uri() != URL:
            decision.ignore()
            return True
    return False


def retry(web, *_):
    GLib.timeout_add_seconds(3, lambda: (web.load_uri(URL), False)[1])
    return True


view.connect('decide-policy', policy)
view.connect('load-failed', retry)
view.connect('web-process-terminated', lambda *_: Gtk.main_quit())
window.add(view)
window.show_all()
view.load_uri(URL)
Gtk.main()
sys.exit(1)
