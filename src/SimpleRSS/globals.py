# PYTHON IMPORTS
from os.path import join
from tempfile import gettempdir, TemporaryDirectory
from typing import TYPE_CHECKING

# ENIGMA IMPORTS
from enigma import getDesktop
from Components.config import config, ConfigSubsection, ConfigSubList, ConfigEnableDisable, ConfigNumber, ConfigSelectionNumber, ConfigText, ConfigSelection
from Tools.Directories import resolveFilename, SCOPE_PLUGINS

# PLUGIN IMPORTS
from . import _  # for localized messages

if TYPE_CHECKING:
	from .ui import RSSPoller


class RSSGlobals:
	MODULE_NAME = __name__.split(".")[-2]
	PLUGIN_EXT = f"Extensions/{MODULE_NAME}"
	HTTP = "http://"
	HTTPS = "https://"
	if (curr_res := getDesktop(0).size().width()) > 2500:
		RESOLUTION = "WQHD"
	elif curr_res > 1300:
		RESOLUTION = "FHD"
	else:
		RESOLUTION = "HD"
	ICON_RESOLUTION = "HD" if RESOLUTION == "HD" else "FHD"
	PLUGINPATH = resolveFilename(SCOPE_PLUGINS, PLUGIN_EXT)
	HD_EXTENSION = "_HD.png"
	PLACE_HOLDER = "{pluginpath}"
	USER_FEED_FILE = join(gettempdir(), MODULE_NAME.lower(), "feeds.xml")
	TEMP_DIRECTORY = TemporaryDirectory(prefix=f"{MODULE_NAME.lower()}-")
	TEMPPATH = TEMP_DIRECTORY.name
	PLACE_HOLDER = "{pluginpath}"
	UPDATE_CALLBACKS = []
	TICKER_VIEW = None
	NOLOGO = "no_logo.png"
	NOPIC = "no_pic.png"
	NEWSLOGO = "latest_news.png"
	NOTIFICATIONID = "SimpleRSSUpdateNotification"
	NS_RDF = "{https://www.w3.org/1999/02/22-rdf-syntax-ns#}"
	NS_RSS_09 = "{https://my.netscape.com/rdf/simple/0.9/}"
	NS_RSS_10 = "{https://purl.org/rss/1.0/}"
	MIMEIMAGES = ["image/jpg", "image/jpeg", "image/png", "image/gif", "image/webp"]
	MIMEVIDEOS = ["video/mp4"]
	MIMEAUDIOS = ["audio/mpeg"]
	EXT2MIME = {".jpg": "image/jpg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp", "mp4": "video/mp4", "mp3": "audio/mpeg"}
	RSS_POLLER: "RSSPoller | None" = None


rssglobals = RSSGlobals

config.plugins.simpleRSS = ConfigSubsection()
simple_rss = config.plugins.simpleRSS
simple_rss.update_notification = ConfigSelection(choices=[("notification", _("Notification")), ("preview", _("Preview")), ("ticker", _("Ticker")), ("none", _("none"))], default="none")
simple_rss.ticker_ypos = ConfigSelectionNumber(0, 100, 1, default=100)
simple_rss.ticker_frequency = ConfigSelectionNumber(20, 200, 5, default=70)
simple_rss.ticker_scrollspeed = ConfigSelectionNumber(1, 16, 1, default=4)
simple_rss.interval = ConfigSelection(choices=[("5", "5"), ("10", "10"), ("15", "15"), ("30", "30"), ("45", "45"), ("60", "60"), ("90", "90"), ("120", "120")], default="15")
simple_rss.feedcount = ConfigNumber(default=0)
simple_rss.autostart = ConfigEnableDisable(default=False)
simple_rss.keep_running = ConfigEnableDisable(default=True)
simple_rss.feed = ConfigSubList()
for _index in range(simple_rss.feedcount.value):
	feed = ConfigSubsection()
	feed.uri = ConfigText(default=RSSGlobals.HTTP, fixed_size=False)
	feed.autoupdate = ConfigEnableDisable(default=True)
	simple_rss.feed.append(feed)
del simple_rss
