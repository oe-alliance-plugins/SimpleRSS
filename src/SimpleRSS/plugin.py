# ENIGMA IMPORTS
from Plugins.Plugin import PluginDescriptor

# PLUGIN IMPORTS
from . import _  # for localized messages


def main(session, **kwargs):
	from .ui import main as open_main
	return open_main(session, **kwargs)


def autostart(reason, **kwargs):
	from .ui import autostart as run_autostart
	return run_autostart(reason, **kwargs)


def Plugins(**kwargs):
	return [
		PluginDescriptor(name="RSS Reader", description=_("A simple to use RSS reader"), icon="plugin.png", where=PluginDescriptor.WHERE_PLUGINMENU, fnc=main, needsRestart=False,),
		PluginDescriptor(where=[PluginDescriptor.WHERE_SESSIONSTART, PluginDescriptor.WHERE_AUTOSTART], fnc=autostart, needsRestart=False,),
		PluginDescriptor(name=_("View RSS..."), description="Let's you view current RSS entries", where=PluginDescriptor.WHERE_EXTENSIONSMENU, fnc=main, needsRestart=False,)
	]
