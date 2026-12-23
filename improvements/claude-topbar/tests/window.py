"""An empty window that calls itself whatever the first argument says. It plays Ghostty in the checks."""
import sys
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
app = Gtk.Application(application_id=sys.argv[1])
app.connect("activate", lambda app: Gtk.ApplicationWindow(application=app, title=sys.argv[1], default_width=500, default_height=300).present())
app.run([])
