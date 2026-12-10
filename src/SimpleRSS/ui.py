# general RSS-documentation: https://cyber.harvard.edu/rss/rss.html

# PYTHON IMPORTS
from os import fdopen, fstat, remove, open as os_open, O_NOFOLLOW, O_RDONLY  # pyright: ignore[reportAttributeAccessIssue]
from os.path import join, exists, isfile, islink
from PIL import Image
from re import search
from requests import get, exceptions
from shutil import copy
from stat import S_ISREG
from traceback import print_exc
from twisted.internet.reactor import callFromThread, callInThread
from xml.etree.ElementTree import tostring, fromstring

# ENIGMA IMPORTS
from enigma import eTimer, eServiceReference, BT_SCALE, BT_KEEP_ASPECT_RATIO, BT_HALIGN_CENTER, BT_VALIGN_CENTER
from Components.ActionMap import ActionMap, HelpableActionMap
from Components.config import config, ConfigSubsection, ConfigText, ConfigEnableDisable
from Components.Pixmap import Pixmap
from Components.PluginComponent import plugins
from Components.ScrollLabel import ScrollLabel
from Components.Sources.List import List
from Components.Sources.StaticText import StaticText
from Plugins.SystemPlugins.Toolkit.TagStrip import strip, strip_readable
from Screens.ChoiceBox import ChoiceBox
from Screens.InfoBar import MoviePlayer
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.Setup import Setup
from Tools import Notifications
from Tools.Directories import isPluginInstalled
from Tools.LoadPixmap import LoadPixmap
from Tools.Notifications import AddPopup, RemovePopup, AddNotificationWithID

# PLUGIN IMPORTS
from . import _  # for localized messages
from .globals import rssglobals  # pyright: ignore[reportMissingImports]


def main(session, **kwargs):  # Main Function
	if config.plugins.simpleRSS.update_notification.value == "ticker" and rssglobals.TICKER_VIEW is None:
		rssglobals.TICKER_VIEW = session.instantiateDialog(RSSTickerView)
	for file in [rssglobals.NEWSLOGO, rssglobals.NOLOGO, rssglobals.NOPIC]:
		if exists(join(rssglobals.PLUGINPATH, "icons/", file)):
			copy(join(rssglobals.PLUGINPATH, "icons/", file), join(rssglobals.TEMPPATH, file))
	if rssglobals.RSS_POLLER is None:  # Create one if we have none (no autostart)
		rssglobals.RSS_POLLER = RSSPoller(session=session)
	else:
		rssglobals.RSS_POLLER.session = session
	if rssglobals.RSS_POLLER.feeds:  # Show Overview when we have feeds
		session.openWithCallback(closed, RSSOverview, rssglobals.RSS_POLLER)
	else:  # Show Setup otherwise
		session.openWithCallback(closed, RSSSetup, rssglobals.RSS_POLLER)  # Plugin window has been closed


def closed():  # If SimpleRSS should not run in Background: shutdown
	if not (config.plugins.simpleRSS.autostart.value or config.plugins.simpleRSS.keep_running.value):
		if rssglobals.RSS_POLLER:
			rssglobals.RSS_POLLER.shutdown()
		rssglobals.RSS_POLLER = None


def autostart(reason, **kwargs):  # Autostart
	if "session" in kwargs:
		if rssglobals.RSS_POLLER:
			rssglobals.RSS_POLLER.session = kwargs["session"]
		if config.plugins.simpleRSS.update_notification.value == "ticker" and rssglobals.TICKER_VIEW is None:
			print(f"[{rssglobals.MODULE_NAME}] Ticker instantiated on autostart")
			rssglobals.TICKER_VIEW = kwargs["session"].instantiateDialog(RSSTickerView)
 # Instanciate when enigma2 is launching, autostart active and session present or installed during runtime
	if reason == 0 and config.plugins.simpleRSS.autostart.value and (not plugins.firstRun or "session" in kwargs):
		rssglobals.RSS_POLLER = RSSPoller(session=kwargs.get("session"))
	elif reason == 1 and rssglobals.RSS_POLLER:
		rssglobals.RSS_POLLER.shutdown()
		rssglobals.RSS_POLLER = None


def download_picfile(url, picfile, resize=None, fixedname=None, callback=None):
	if url and picfile:
		try:
			header = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/116.0", "Accept": "text/xml"}
			response = get(url, headers=header, timeout=(3.05, 6))
			response.raise_for_status()
			picfile = picfile.replace("jpeg", ".jpg")
			if fixedname:
				picfile = fixedname
		except exceptions.RequestException as err:
			print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'download_picfile': troubles accessing URL'{str(err)}'")
			return
		if exists(picfile[:picfile.rfind("/")]):
			with open(picfile, "wb") as f:
				f.write(response.content)
			isnotpng = not picfile.endswith(".png")
			if resize or isnotpng:
				try:  # in case PIL cannot handle picture format
					img = Image.open(picfile)
					if resize:
						img.thumbnail(resize, Image.Resampling.LANCZOS)  # resize, keeping aspect ratio and antialiasing
					pngfile = f'{picfile[:picfile.rfind(".")]}.png'
					img.save(pngfile, format="png", lossless=True)  # forced save as PNG because some boxes (e.g. HD51) wrongly display JPGs transparently
					img.close()
				except Exception as err:
					pngfile = join(rssglobals.TEMPPATH, rssglobals.NOPIC)
					print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'download_picfile': unsupported or invalid picture format for '{str(err)}': {pngfile}")
				if isnotpng and exists(picfile):
					remove(picfile)
			else:
				pngfile = picfile
			if callback:
				callback()
	else:
		print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'download_picfile': missing link or picfile.")


def url2filename(url, forcepng=False):
	url = cleanup_url(url)
	return f"{hash(url)}.png" if forcepng else f'{hash(url)}{url[url.rfind("."):]}'.replace(".jpeg", ".jpg")


def cleanup_url(url):
	if "?" in url:  # remove all stuff behind '?', e.g. 'pic.jpg?w=1200&h=675&crop=1'
		url = url[:url.rfind("?")]
	return url


def is_extension_supported(name, supportlist=rssglobals.MIMEIMAGES):
	return name[name.rfind("."):] in [f'.{type[type.rfind("/") + 1:]}' for type in supportlist]  # extension supported?


class RSSTickerView(Screen):
	skin = """
	<screen name="RSS_TickerView" position="51,1026" size="1818,54" resolution="1920,1080" flags="wfNoBorder" backgroundColor="transparent">
		<ePixmap position="0,0" size="1818,54" zPosition="0" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/SimpleRSS/icons/ticker_bg_fHD.png" transparent="1" alphatest="blend" backgroundColor="transparent"/>
		<ePixmap position="0,0" size="1818,54" zPosition="10" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/SimpleRSS/icons/ticker_fg_fHD.png" transparent="1" alphatest="blend" backgroundColor="transparent"/>
		<widget source="newsLabel" render="RunningText" options="movetype=running,step=4,steptime=70,direction=left,startpoint=1670,wrap=1,always=0,repeat=2,oneshot=1" position="120,0" size="1670,54" font="Regular;36" halign="right" valign="center" noWrap="1" zPosition="1" foregroundColor="white" transparent="1" />
		<widget source="global.CurrentTime" render="Label" position="4,0" size="111,54" backgroundColor="#00FFFFFF" foregroundColor="black" transparent="1" zPosition="2" font="Regular;36" valign="center" halign="center">
			<convert type="ClockToText">Format:%H:%M</convert>
		</widget>
	</screen>"""

	def __init__(self, session):
		screen_tag_start = self.skin.find("<screen ")
		screen_tag_end = self.skin.find(">", screen_tag_start)
		position_marker = 'position="'
		position_start = self.skin.find(position_marker, screen_tag_start, screen_tag_end)
		if position_start != -1:
			position_start += len(position_marker)
			position_end = self.skin.find('"', position_start, screen_tag_end)
			if position_end != -1:
				old_position = self.skin[position_start:position_end]
				new_position = f'{old_position.split(",")[0]},{int(10.26 * int(config.plugins.simpleRSS.ticker_ypos.value))}'
				self.skin = self.skin[:position_start] + new_position + self.skin[position_end:]
		newoptions = [
			f"steptime={config.plugins.simpleRSS.ticker_frequency.value}",
			f"step={config.plugins.simpleRSS.ticker_scrollspeed.value}",
		]
		options = search(r'options\s*="(.*?)"', self.skin)
		if options:
			options = options.group(1)
			for option in options.split(","):
				if not option.startswith(("steptime=", "step=")):
					newoptions.append(option)
			newoptions = ",".join(newoptions)
			self.skin = self.skin.replace(options, newoptions)  # …and add/replace it with own entries
		if rssglobals.RESOLUTION == "HD":
			self.skin = self.skin.replace("_fHD.png", "_HD.png")
		Screen.__init__(self, session)
		self.skinName = ["RSSTickerView", "RSS_TickerView"]
		self["newsLabel"] = StaticText()

	def update_text(self, feed):
		text = f'{_("New Items")}: {" +++ ".join(item[0] for item in feed.history)}'
		self["newsLabel"].setText(text)

	def display(self, feed=None):
		if feed:
			self.update_text(feed)
		self.show()


class RSSFeedEdit(Setup):
	def __init__(self, session, ident):
		self.ident = ident
		Setup.__init__(self, session, "RSSFeedEdit", plugin=rssglobals.PLUGIN_EXT, PluginLanguageDomain=rssglobals.MODULE_NAME)

	def createSetup(self, appendItems=None, prependItems=None):
		feed = config.plugins.simpleRSS.feed[self.ident]
		items = [
			(_("Autoupdate"), feed.autoupdate),
			(_("Feed URI"), feed.uri)
		]
		Setup.createSetup(self, appendItems=items + (appendItems or []), prependItems=prependItems)


class RSSSetup(Setup):
	def __init__(self, session, rss_poller=None):
		self.rss_poller = rss_poller
		Setup.__init__(self, session, "RSSsetup", plugin=rssglobals.PLUGIN_EXT, PluginLanguageDomain=rssglobals.MODULE_NAME)
		self.skinName.insert(0, "RSS_Setup")
		self["key_blue"] = StaticText(_("Feeds"))
		self["entryActions"] = HelpableActionMap(self, ["ColorActions"], {
			"blue": (self.open_feed_setup, _("Manage RSS feeds"))
		}, prio=0, description=rssglobals.MODULE_NAME)
		self.addSaveNotifier(self.save_settings)

	def open_feed_setup(self):
		self.session.openWithCallback(self.feed_setup_closed, RSSFeedSetup)

	def feed_setup_closed(self, result=None):
		if self.rss_poller:
			self.rss_poller.trigger_reload()

	def save_settings(self):
		self.notification_changed(config.plugins.simpleRSS.update_notification)
		if self.rss_poller:
			self.rss_poller.trigger_reload()

	def notification_changed(self, instance):
		if instance.value == "ticker":
			if rssglobals.TICKER_VIEW is None:
				rssglobals.TICKER_VIEW = self.session.instantiateDialog(RSSTickerView)
		elif rssglobals.TICKER_VIEW:
			self.session.deleteDialog(rssglobals.TICKER_VIEW)
			rssglobals.TICKER_VIEW = None


class RSSFeedSetup(Setup):
	def __init__(self, session):
		Setup.__init__(self, session, "RSSFeedSetup", plugin=rssglobals.PLUGIN_EXT, PluginLanguageDomain=rssglobals.MODULE_NAME)
		self["key_menu"].setText(_("Import"))
		self["key_yellow"] = StaticText(_("New"))
		self["key_blue"] = StaticText(_("Delete"))
		self["feedActions"] = HelpableActionMap(self, ["ColorActions", "MenuActions"], {
			"blue": (self.delete, _("Delete")),
			"yellow": (self.new, _("New")),
			"menu": (self.choice_import_source, _("Import feeds"))
		}, prio=0, description=rssglobals.MODULE_NAME)
		self.addSaveNotifier(self.save_feed_list)

	def createSetup(self, appendItems=None, prependItems=None):
		items = [(_("Feed"), feed.uri) for feed in config.plugins.simpleRSS.feed]
		Setup.createSetup(self, appendItems=items + (appendItems or []), prependItems=prependItems)

	def element_changed(self, instance=None):
		self.createSetup()

	def delete(self):
		if config.plugins.simpleRSS.feed:
			self.session.openWithCallback(self.delete_confirm, MessageBox, _("Really delete this entry?\nIt cannot be recovered!"), MessageBox.TYPE_YESNO, timeout=30, default=False)

	def delete_confirm(self, result):
		if result:
			ident = self["config"].getCurrentIndex()
			del config.plugins.simpleRSS.feed[ident]
			config.plugins.simpleRSS.feedcount.value = len(config.plugins.simpleRSS.feed)
			config.plugins.simpleRSS.feedcount.save()
			config.plugins.simpleRSS.feed.save()
			self.createSetup()

	def keySelect(self):
		ident = self["config"].getCurrentIndex()
		if ident < len(config.plugins.simpleRSS.feed):
			self.session.openWithCallback(self.element_changed, RSSFeedEdit, ident)

	def key_select(self):
		self.keySelect()

	def choice_import_source(self):
		possible_actions = (
			(rssglobals.USER_FEED_FILE, "user"),
			(join(rssglobals.PLUGINPATH, "feeds.xml"), "plugin")
		)
		self.session.openWithCallback(self.import_feedlist, ChoiceBox, _("Import feeds from:"), possible_actions)

	def import_feedlist(self, result):
		if not result:
			return
		feedfile = result[0]
		if islink(feedfile) or not isfile(feedfile):
			print(f"[{rssglobals.MODULE_NAME}] File '{feedfile}' was not found, import was aborted!")
			self.session.open(MessageBox, f'{_("File")} \'{feedfile}\' {_("was not found, import was aborted!")}', type=MessageBox.TYPE_ERROR, timeout=5)
			return
		success = 0
		dupes = 0
		try:
			simple_rss = config.plugins.simpleRSS
			descriptor = os_open(feedfile, O_RDONLY | O_NOFOLLOW)
			with fdopen(descriptor, encoding="utf-8") as source:
				if not S_ISREG(fstat(source.fileno()).st_mode):
					raise ValueError("Import path is not a regular file")
				xmlroot = fromstring(source.read())
				uris = []
				for child in xmlroot:
					if child.tag != "feed":
						continue
					uri_element = child.find("url")
					if uri_element is not None and uri_element.text:
						uris.append(uri_element.text.strip())
				known_uris = {feed.uri.value for feed in simple_rss.feed}
				for uri in uris:
					if not uri or uri in known_uris:
						print(f"[{rssglobals.MODULE_NAME}] Found double or empty feed: '{uri}'")
						dupes += 1
						continue
					ident = self.add_entry()
					simple_rss.feed[ident].uri.value = uri
					known_uris.add(uri)
					success += 1
					print(f"[{rssglobals.MODULE_NAME}] Feed was imported: '{uri}'")
			if success:
				simple_rss.feedcount.value = len(simple_rss.feed)
				simple_rss.feedcount.save()
				simple_rss.feed.save()
		except Exception as err:
			print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'import_feedlist' - xml-file was corrupt:\n{str(err)}")
			self.session.open(MessageBox, _(f"Xml-file '{feedfile}' was corrupt:\n{str(err)}"), type=MessageBox.TYPE_ERROR, timeout=5)
			return
		print(f"[{rssglobals.MODULE_NAME}] Importing '{feedfile}': {success} successfully, {dupes} double")
		self.session.open(MessageBox, f'{_("Importing")} \'{feedfile}\'\n{success} {_("feeds were imported successfully")}\n{dupes} {_("feeds were double and not imported")}', type=MessageBox.TYPE_INFO, timeout=10)
		self.element_changed()

	def add_entry(self):  # create entry
		feed = config.plugins.simpleRSS.feed
		s = ConfigSubsection()
		s.uri = ConfigText(default=rssglobals.HTTP, fixed_size=False)
		s.autoupdate = ConfigEnableDisable(default=True)
		ident = len(feed)
		feed.append(s)
		return ident

	def new(self):
		self.session.openWithCallback(self.conditional_new, RSSFeedEdit, self.add_entry())  # use default

	def conditional_new(self):
		feed = config.plugins.simpleRSS.feed
		ident = len(feed) - 1
		uri = feed[ident].uri
		if uri.value == rssglobals.HTTP:  # Check if new feed differs from default
			del feed[ident]
		config.plugins.simpleRSS.feedcount.value = len(feed)
		config.plugins.simpleRSS.feedcount.save()
		feed.save()
		self.createSetup()

	def save_feed_list(self):
		config.plugins.simpleRSS.feedcount.value = len(config.plugins.simpleRSS.feed)
		config.plugins.simpleRSS.feedcount.save()
		config.plugins.simpleRSS.feed.save()


class RSSSummary(Screen):
	skin = """
	<screen name="RSS_Summary" position="0,0" size="198,96" resolution="1920,1080" title="Simple RSS Reader Summary" flags="wfNoBorder" backgroundColor="transparent">
		<widget source="parent.Title" render="Label" position="9,6" size="180,32" font="Regular;27" />
		<widget source="entry" render="Label" position="9,38" size="180,32" font="Regular;24" />
		<widget source="global.CurrentTime" render="Label" position="84,69" size="123,27" font="Regular;24" >
			<convert type="ClockToText">WithSeconds</convert>
		</widget>
	</screen>"""

	def __init__(self, session, parent):
		self.session = session
		Screen.__init__(self, session, parent)
		self.skinName = ["RSSSummary", "RSS_Summary"]
		self["entry"] = StaticText("")
		parent.on_changed_entry.append(self.selection_changed)
		self.onShow.append(parent.update_info)
		self.onClose.append(self.remove_watcher)

	def remove_watcher(self):
		if self.parent:
			self.parent.on_changed_entry.remove(self.selection_changed)

	def selection_changed(self, text):
		self["entry"].text = text


class RSSBaseView(Screen):  # Base Screen for all Screens used in SimpleRSS
	def __init__(self, session, poller):
		self.rss_poller = poller
		Screen.__init__(self, session)
		self.on_changed_entry = []
		self.poll_dialog = None

	def createSummary(self):  # type: ignore[override]
		return RSSSummary

	def error_polling(self, errmsg=""):  # An error occured while polling
		self.session.open(MessageBox, _("Error while parsing Feed, this usually means there is something wrong with it."), type=MessageBox.TYPE_ERROR, timeout=3)
		if self.poll_dialog:  # Don't show "we're updating"-dialog any longer
			self.poll_dialog.close()
			self.poll_dialog = None

	def single_update(self, feedid):  # Don't do anything if we have no poller
		if self.rss_poller:
			callInThread(self.rss_poller.single_poll, feedid, errorback=self.error_polling)  # Tell Poller to poll
			# Open Dialog and save locally
			self.poll_dialog = self.session.open(MessageBox, _("Update is being done in Background.\nContents will automatically be updated when it's done."), type=MessageBox.TYPE_INFO, timeout=3)

	def find_enclosure(self, enclosures):
		enclist = []
		for enclosure in enclosures:
			if enclosure[1] in rssglobals.MIMEIMAGES + rssglobals.MIMEVIDEOS + rssglobals.MIMEAUDIOS:
				enclist.append((enclosure[0].strip(), enclosure[1]))
		enclist = list(dict.fromkeys(enclist))  # remove dupes
		return enclist


class RSSEntryView(RSSBaseView):  # Shows a RSS Item
	skin = """
	<screen name="RSS_EntryView" position="0,0" size="1920,1080" resolution="1920,1080" title="Simple RSS Reader" flags="wfNoBorder" backgroundColor="transparent">
		<eLabel name="line" position="60,37" zPosition="-10" size="1800,975" backgroundColor="#1A0F0F0F" />
		<eLabel name="line" position="60,132" size="1800,1" backgroundColor="#00FFFFFF" zPosition="0" />
		<widget source="global.CurrentTime" render="Label" position="1640,45" size="210,90" font="Regular;75" noWrap="1" halign="center" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Default</convert>
		</widget>
		<widget source="global.CurrentTime" render="Label" position="1400,45" size="240,40" font="Regular;24" noWrap="1" halign="right" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Format:%A</convert>
		</widget>
		<widget source="global.CurrentTime" render="Label" position="1400,81" size="240,40" font="Regular;24" noWrap="1" halign="right" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Format:%e. %B</convert>
		</widget>
		<widget source="title" render="Label" position="87,54" size="787,75" valign="bottom" font="Regular;51" noWrap="1" foregroundColor="#00b3b3b3" backgroundColor="#1A0F0F0F" transparent="1" />
		<widget source="info" render="Label" position="285,154" size="1050,48" font="Regular;36" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="1" />
		<widget name="feedlogo" position="105,142" size="120,60" alphatest="blend" />
		<eLabel name="line" position="97,210" size="1725,1" backgroundColor="#00FFFFFF" />
		<widget name="picture" position="105,240" size="382,214" alphatest="blend" transparent="1" zPosition="1" />
		<widget source="enctext" render="Label" position="105,465" size="381,48" font="Regular;33" halign="center" noWrap="1" foregroundColor="black" backgroundColor="grey" transparent="0" />
		<widget source="enclist" render="Listbox" position="105,513" size="381,432" scrollbarMode="showOnDemand" backgroundColor="#1A202020" foregroundColor="#00FFFFFF" transparent="0">
			<convert type="TemplatedMultiContent">
				{"template": [MultiContentEntryText(pos=(0,0), size=(381,48), font=0, flags=RT_HALIGN_CENTER|RT_VALIGN_CENTER, text=0)], "fonts": [gFont("Regular",30)], "itemHeight":48}
			</convert>
		</widget>
		<widget name="content" position="525,225" size="1335,780" font="Regular;33" scrollbarMode="showOnDemand" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="0" />
	</screen>"""

	def __init__(self, session, data, cur_idx=None, entries=None, feed_title="", feed_logo=""):
		RSSBaseView.__init__(self, session, None)
		self.session = session
		self.data = data
		self.feed_title = feed_title
		self.cur_idx = cur_idx
		self.entries = entries
		self.feedpng = feed_logo
		self.enclist = []
		self.pngfile = join(rssglobals.TEMPPATH, "entrypic.png")
		self.picsize = (382, 214) if rssglobals.RESOLUTION == "fHD" else (255, 143)
		Screen.__init__(self, session)
		self.skinName = ["RSSEntryView", "RSS_EntryView"]
		self["title"] = StaticText(_("Simple RSS Reader EntryView"))
		self["info"] = StaticText(f'{_("Entry")} {cur_idx + 1}/{entries}') if cur_idx is not None and entries is not None else StaticText()
		self["feedlogo"] = Pixmap()
		self["picture"] = Pixmap()
		self["enctext"] = StaticText(_("Enclosures"))
		self["enclist"] = List([])
		self["content"] = ScrollLabel(''.join((data[0], '\n\n', data[2], '\n\n', str(len(data[3])), ' ', _("Enclosures")))) if data else ScrollLabel()
		self["actions"] = ActionMap(
			["OkCancelActions", "DirectionActions", "ChannelSelectBaseActions"],
			{
				"ok": self.show_enclosure,
				"cancel": self.__close,
				"up": self.key_up,
				"down": self.key_down,
				"right": self.key_page_down,
				"left": self.key_page_up,
				"nextBouquet": self.key_page_down,
				"prevBouquet": self.key_page_up
			}, -1
		)
		self.onLayoutFinish.append(self.update_title)

	def update_title(self):
		feedpng = self.feedpng or join(rssglobals.TEMPPATH, rssglobals.NEWSLOGO)
		if exists(feedpng):
			self["feedlogo"].instance.setPixmapScaleFlags(BT_SCALE | BT_KEEP_ASPECT_RATIO | BT_HALIGN_CENTER | BT_VALIGN_CENTER)
			self["feedlogo"].instance.setPixmapFromFile(feedpng)
			self["feedlogo"].show()
		else:
			self["feedlogo"].hide()
		self["picture"].hide()
		self.setTitle(f'{_("Simple RSS Reader:")} {self.feed_title}')
		self["info"].text = f'{_("Entry")} {self.cur_idx + 1}/{self.entries}' if self.cur_idx is not None and self.entries else ""
		data = self.data
		self["content"].setText(''.join((data[0], '\n\n', data[2])) if data else _("No such Item."))
		if data:
			enclist = RSSBaseView.find_enclosure(self, data[3])
			for enclosure in enclist:
				picfile = join(rssglobals.TEMPPATH, url2filename(enclosure[0]))
				if is_extension_supported(picfile) and not exists(self.pngfile):
					callInThread(download_picfile, enclosure[0], picfile, resize=self.picsize, fixedname=self.pngfile, callback=self.refresh_pic)
			if not enclist:
				enclist = [(None, _("{no attachments found}"))]
			self["enclist"].setList([enclosure[1] for enclosure in enclist])
			self.enclist = enclist
		self.update_info()

	def update_info(self):
		text = self.data[0] if self.data else _("No such Item.")
		for x in self.on_changed_entry:
			x(text)
		self.refresh_pic()

	def refresh_pic(self):
		pngfile = self.pngfile if exists(self.pngfile) else join(rssglobals.TEMPPATH, rssglobals.NOPIC)
		self["picture"].instance.setPixmapScaleFlags(BT_SCALE | BT_KEEP_ASPECT_RATIO | BT_HALIGN_CENTER | BT_VALIGN_CENTER)
		self["picture"].instance.setPixmapFromFile(pngfile)
		self["picture"].show()

	def show_enclosure(self):
		currindex = self["enclist"].getSelectedIndex()
		if currindex < len(self.enclist):
			if self.enclist[currindex][1] in rssglobals.MIMEIMAGES:
				self.filename = join(rssglobals.TEMPPATH, f"full_{url2filename(self.enclist[currindex][0])}")
				if exists(self.filename):
					self.show_fullpic()
				else:
					callInThread(download_picfile, self.enclist[currindex][0], self.filename, callback=self.show_fullpic)
			elif self.enclist[currindex][1] in rssglobals.MIMEVIDEOS + rssglobals.MIMEAUDIOS:
				sref = eServiceReference(4097, 0, self.enclist[currindex][0])
				sref.setName("SimpleRSS Stream")
				self.session.open(MoviePlayer, sref)
			elif self.enclist[0][0]:
				self.session.open(MessageBox, _("Sorry, this attachment cannot be opened: unsupported MIME type"), type=MessageBox.TYPE_ERROR, timeout=5)

	def show_fullpic(self):
		pngfile = join(rssglobals.TEMPPATH, f'{self.filename[:self.filename.rfind(".")]}.png')
		piclist = []
		if exists(pngfile):
			piclist.append(((pngfile, False), None))
		if piclist:
			if isPluginInstalled("PicturePlayer"):
				from Plugins.Extensions.PicturePlayer import ui
				self.session.open(ui.Pic_Full_View, piclist, 0, rssglobals.TEMPPATH)
			else:
				self.session.open(MessageBox, _("Plugin 'PicturePlayer' not found!\n\nIn order to view pictures, please install it from plugin feed"), type=MessageBox.TYPE_ERROR, timeout=5)

	def key_up(self):
		if self.enclist:
			self["enclist"].up()
		else:
			self["content"].pageUp()

	def key_down(self):
		if self.enclist:
			self["enclist"].down()
		else:
			self["content"].pageDown()

	def key_page_up(self):
		self["content"].pageUp()

	def key_page_down(self):
		self["content"].pageDown()

	def __close(self):
		if exists(self.pngfile):
			remove(self.pngfile)
		self.close()


class RSSFeedView(RSSBaseView):  # Shows a RSS-Feed
	skin = """
<screen name="RSS_FeedView" position="0,0" size="1920,1080" resolution="1920,1080" title="Simple RSS Reader" flags="wfNoBorder" backgroundColor="transparent">
		<eLabel name="line" position="60,37" zPosition="-10" size="1800,975" backgroundColor="#1A0F0F0F" />
		<eLabel name="line" position="60,132" size="1800,1" backgroundColor="#00FFFFFF" zPosition="0" />
		<widget source="global.CurrentTime" render="Label" position="1640,45" size="210,90" font="Regular;75" noWrap="1" halign="center" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Default</convert>
		</widget>
		<widget source="global.CurrentTime" render="Label" position="1400,45" size="240,40" font="Regular;24" noWrap="1" halign="right" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Format:%A</convert>
		</widget>
		<widget source="global.CurrentTime" render="Label" position="1400,81" size="240,40" font="Regular;24" noWrap="1" halign="right" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Format:%e. %B</convert>
		</widget>
		<widget source="title" render="Label" position="87,54" size="787,75" valign="bottom" font="Regular;51" noWrap="1" foregroundColor="#00b3b3b3" backgroundColor="#1A0F0F0F" transparent="1" />
		<widget source="info" render="Label" position="285,154" size="1050,48" font="Regular;36" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="1" />
		<widget name="feedlogo" position="105,142" size="120,60" alphatest="blend" />
		<eLabel name="line" position="97,210" size="1725,1" backgroundColor="#00FFFFFF" />
		<widget source="content" render="Listbox" size="1050,720" position="97,225" scrollbarMode="showOnDemand" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="0">
			<convert type="TemplatedMultiContent">
				{"templates":
					{"default": (120,[
						MultiContentEntryPixmap(pos=(0,0), size=(1050,10), png=1),  # line separator
						MultiContentEntryPixmapAlphaBlend(pos=(7,7), size=(225,105), flags=BT_SCALE|BT_KEEP_ASPECT_RATIO|BT_HALIGN_CENTER|BT_VALIGN_CENTER, png=2),  # entrypicture
						MultiContentEntryPixmapAlphaBlend(pos=(82,22), size=(75,75), png=3),  # streamicon
						MultiContentEntryText(pos=(240,7), size=(795,105), font=0, flags=RT_HALIGN_LEFT|RT_VALIGN_CENTER|RT_WRAP, text=0)  # feedtext
					]),
					"news": (120,[
						MultiContentEntryPixmap(pos=(0,0), size=(1050,10), png=1),  # line separator
						MultiContentEntryText(pos=(15,7), size=(990,110), font=0, flags=RT_HALIGN_LEFT|RT_VALIGN_CENTER|RT_WRAP, text=0)  # feedtext
					])
					},
					"fonts": [gFont("Regular",30)],
					"itemHeight":120
					}
			</convert>
		</widget>
		<widget source="summary" render="Label" position="1215,225" size="615,705" font="Regular;31" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="1" />
	</screen>"""

	def __init__(self, session, feed=None, new_items=False, rss_poller=None, parent=None, ident=None):
		# structure of feed.history: ["titletext", "homepage-URL", "summarytext", "picture-URL"]
		RSSBaseView.__init__(self, session, rss_poller)
		self.session = session
		Screen.__init__(self, session)
		self.skinName = ["RSSFeedView", "RSS_FeedView"]
		self.feed = feed  # current feed
		self.new_items = new_items
		self.parent = parent  # restore, because 'Screen.__init' will set self.parent = 'Screen of Skin'
		self.ident = ident
		self.nopic = join(rssglobals.TEMPPATH, rssglobals.NOPIC)
		self.picsize = (225, 105) if rssglobals.RESOLUTION == "fHD" else (150, 70)
		self["feedlogo"] = Pixmap()
		self["title"] = StaticText(_("Simple RSS Reader Feedview"))
		self["content"] = List([])
		self["summary"] = StaticText()
		self["info"] = StaticText()
		self["key_bouquet"] = StaticText(_("change feed"))
		if not new_items:
			self["actions"] = ActionMap(
				["ColorActions", "OkCancelActions", "DirectionActions", "MenuActions"],
				{
					"ok": self.show_current_entry,
					"cancel": self.close,
					"chplus": self.key_page_up,
					"chminus": self.key_page_down,
					"moveDown": self.next_feed,
					"moveUp": self.prev_feed,
					"menu": self.menu
				}, -1
			)
			self.onLayoutFinish.append(self.__show)
			self.onClose.append(self.__close)
			self.timer = None
		else:
			self["actions"] = ActionMap(["OkCancelActions"], {"cancel": self.close})
			self.timer = eTimer()
			self.timer.callback.append(self.timer_tick)
			self.onExecBegin.append(self.start_timer)
		linefile = join(rssglobals.PLUGINPATH, f"icons/line_{rssglobals.RESOLUTION}.png")
		self.linepix = LoadPixmap(cached=True, path=linefile if exists(linefile) else join(rssglobals.TEMPPATH, rssglobals.NOPIC))
		streamfile = join(rssglobals.PLUGINPATH, f"icons/streamicon_{rssglobals.RESOLUTION}.png")
		self.streampix = LoadPixmap(cached=True, path=streamfile) if exists(streamfile) else None
		self["content"].onSelectionChanged.append(self.update_info)
		self.onLayoutFinish.append(self.on_layout_finished)

	def on_layout_finished(self):
		self["content"].style = "news" if self.feed and self.feed.title == _("New Items") else "default"
		self.update_title()

	def update_title(self):
		self.build_skin_list()
		self.update_info()
		logopng = join(rssglobals.TEMPPATH, rssglobals.NEWSLOGO) if self.feed and self.feed.title == _("New Items") else join(rssglobals.TEMPPATH, rssglobals.NOLOGO)
		if self.feed and self.feed.logo_url:
			logofile = url2filename(self.feed.logo_url, forcepng=True)
			if is_extension_supported(logofile):
				logopng = join(rssglobals.TEMPPATH, logofile)
		if exists(logopng):
			self["feedlogo"].instance.setPixmapScaleFlags(BT_SCALE | BT_KEEP_ASPECT_RATIO | BT_HALIGN_CENTER | BT_VALIGN_CENTER)
			self["feedlogo"].instance.setPixmapFromFile(logopng)
			self["feedlogo"].show()
		else:
			self["feedlogo"].hide()
		if self.feed:
			self.setTitle(f'{_("Simple RSS Reader:")} {self.feed.title or self.feed.description}')

	def start_timer(self):
		if self.timer:
			self.timer.startLongTimer(5)

	def timer_tick(self):
		if self.timer:
			self.timer.callback.remove(self.timer_tick)
		self.close()

	def __show(self):
		self.rss_poller.add_callback(self.poll_callback)

	def __close(self):
		if self.timer:
			self.timer.callback.remove(self.timer_tick)
			self.timer = None
		self.rss_poller.remove_callback(self.poll_callback)

	def poll_callback(self, ident=None):
		print(f"[{rssglobals.MODULE_NAME}] SimpleRSSFeed called back")
		if (ident is None or (isinstance(ident, int) and ident + 1 == self.feed)) and self.feed:
			self.build_skin_list()
			self.update_title()
			self.update_info()

	def build_skin_list(self):
		skinlist = []
		if self.feed:
			for content in self.feed.history:
				pngfile = self.nopic
				streampix = None
				if self.feed and self.feed.title != _("New Items"):  # exclude collecting channel "New Items"
					for enclosure in RSSBaseView.find_enclosure(self, content[3]):
						picfile = join(rssglobals.TEMPPATH, url2filename(enclosure[0]))
						if pngfile == self.nopic and is_extension_supported(picfile):  # catch first supported picture-url in list of attachments
							pngfile = f'{picfile[:picfile.rfind(".")]}.png'
							if not exists(pngfile):
								callInThread(download_picfile, enclosure[0], picfile, resize=self.picsize, callback=self.refresh_pics)
								pngfile = self.nopic
						if not streampix and enclosure[1] in rssglobals.MIMEVIDEOS + rssglobals.MIMEAUDIOS:  # is a supported stream-url in list of attachments
							streampix = self.streampix
				picpix = LoadPixmap(cached=True, path=pngfile if exists(pngfile) else join(rssglobals.TEMPPATH, rssglobals.NOPIC))
				skinlist.append((content[0], self.linepix, picpix, streampix))
			self["content"].updateList(skinlist)

	def refresh_pics(self):
		skinlist = []
		if self.feed:
			for content in self.feed.history:
				picurl = ""
				streampix = None
				for enclosure in RSSBaseView.find_enclosure(self, content[3]):
					if not picurl and enclosure[1] in rssglobals.MIMEIMAGES:  # catch first supported picture-url in list of attachments
						picurl = enclosure[0]
					if not streampix and enclosure[1] in rssglobals.MIMEVIDEOS + rssglobals.MIMEAUDIOS:  # is a supported stream-url in list of attachments
						streampix = self.streampix
				pngfile = join(rssglobals.TEMPPATH, url2filename(picurl, forcepng=True)) if picurl else self.nopic
				picpix = LoadPixmap(cached=True, path=pngfile if exists(pngfile) else join(rssglobals.TEMPPATH, rssglobals.NOPIC))
				skinlist.append((content[0], self.linepix, picpix, streampix))
			self["content"].updateList(skinlist)

	def update_info(self):
		if self.feed and self.feed.history:
			cur_idx = self["content"].index % len(self.feed.history)
			curr_entry = self.feed.history[cur_idx]
			if curr_entry:
				self["summary"].text = curr_entry[2]
				if self.feed:
					self["info"].text = f'{_("Entry")} {cur_idx + 1}/{len(self.feed.history)} - {self.feed.title}'
				summary_text = curr_entry[0]
			else:
				self["summary"].text = _("Feed is empty.")
				self["info"].text = ""
				summary_text = _("Feed is empty.")
			for x in self.on_changed_entry:
				x(summary_text)

	def menu(self):
		if self.ident and self.ident > 0:
			self.single_update(self.ident - 1)

	def next_entry(self):
		self["content"].selectNext()
		if self.feed:
			cur_idx = self["content"].index % len(self.feed.history)
			return (self.feed.history[cur_idx], cur_idx, len(self.feed.history))

	def previous_entry(self):
		self["content"].selectPrevious()
		if self.feed:
			cur_idx = self["content"].index % len(self.feed.history)
			return (self.feed.history[cur_idx], cur_idx, len(self.feed.history))

	def next_feed(self):
		if self.parent and self.ident:
			self.ident = (self.ident + 1) % len(self.parent)
			if not self.ident:  # exclude collecting channel "New Items"
				self.ident = 1
			self.feed = self.parent[self.ident][0]
			self.jump_feed()

	def prev_feed(self):
		if self.parent and self.ident:
			self.ident = (self.ident - 1) % len(self.parent)
			if not self.ident:  # exclude collecting channel "New Items"
				self.ident = len(self.parent) - 1
			self.feed = self.parent[self.ident][0]
			self.jump_feed()

	def jump_feed(self):
		self["content"].index = 0
		self.build_skin_list()
		self.update_info()
		self.update_title()

	def check_empty(self):
		if self.ident and self.feed and self.ident > 0 and not len(self.feed.history):
			self.single_update(self.ident - 1)

	def show_current_entry(self):
		if self.feed:
			cur_idx = self["content"].index % len(self.feed.history)
			curr_entry = self.feed.history[cur_idx]
			if curr_entry and self.feed:
				if self.feed.logo_url:
					pngfile = join(rssglobals.TEMPPATH, url2filename(self.feed.logo_url, forcepng=True))
				else:
					pngfile = join(rssglobals.TEMPPATH, rssglobals.NEWSLOGO) if self.feed.title == _("New Items") else join(rssglobals.TEMPPATH, rssglobals.NOLOGO)
				self.session.openWithCallback(self.update_info, RSSEntryView, curr_entry, cur_idx=cur_idx, entries=len(self.feed.history), feed_title=self.feed.title, feed_logo=pngfile)

	def key_page_up(self):
		self["content"].pageUp()

	def key_page_down(self):
		self["content"].pageDown()


class RSSOverview(RSSBaseView):  # Shows an Overview over all RSS-Feeds known to RSSPoller
	skin = """
	<screen name="RSS_Overview" position="0,0" size="1920,1080" resolution="1920,1080" title="Simple RSS Reader" flags="wfNoBorder" backgroundColor="transparent">
		<eLabel name="line" position="60,37" zPosition="-10" size="1800,975" backgroundColor="#1A0F0F0F" />
		<eLabel name="line" position="60,132" size="1800,2" backgroundColor="#00FFFFFF" zPosition="0" />
		<widget source="global.CurrentTime" render="Label" position="1640,45" size="210,90" font="Regular;75" noWrap="1" halign="center" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Default</convert>
		</widget>
		<widget source="global.CurrentTime" render="Label" position="1400,45" size="240,40" font="Regular;24" noWrap="1" halign="right" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Format:%A</convert>
		</widget>
		<widget source="global.CurrentTime" render="Label" position="1400,81" size="240,40" font="Regular;24" noWrap="1" halign="right" valign="bottom" foregroundColor="#00FFFFFF" backgroundColor="#1A0F0F0F" transparent="1">
			<convert type="ClockToText">Format:%e. %B</convert>
		</widget>
		<widget source="title" render="Label" position="87,54" size="787,75" valign="bottom" font="Regular;51" noWrap="1" foregroundColor="#00b3b3b3" backgroundColor="#1A0F0F0F" transparent="1" />
		<widget source="info" render="Label" position="97,150" size="705,48" font="Regular;36" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="1" />
		<widget source="summary" render="Label" position="810,150" size="345,48" font="Regular;36" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="1" halign="right" />
		<!-- <eLabel name="line" position="97,225" size="1723,2" backgroundColor="#00FFFFFF" /> -->
		<widget source="content" render="Listbox" size="1740,705" position="97,225" scrollbarMode="showOnDemand" backgroundColor="#1A0F0F0F" foregroundColor="#00FFFFFF" transparent="1">
			<convert type="TemplatedMultiContent">
				{"template": [
					MultiContentEntryPixmap(pos=(0,0), size=(1740,10), png=2),  # line separator
					MultiContentEntryPixmapAlphaBlend(pos=(7,18), size=(225,105), flags=BT_SCALE|BT_KEEP_ASPECT_RATIO|BT_HALIGN_CENTER|BT_VALIGN_CENTER, png=3),  # feedlogo
					MultiContentEntryText(pos=(240,7), size=(1482,45), font=0, flags=RT_HALIGN_LEFT|RT_VALIGN_CENTER|RT_WRAP, text=0),  # title
					MultiContentEntryText(pos=(240,54), size=(1482,80), font=1, flags=RT_HALIGN_LEFT|RT_VALIGN_TOP|RT_WRAP, text=1)  # description
					],
				"fonts": [gFont("Regular",33), gFont("Regular",30)],
				"itemHeight":141
				}
			</convert>
		</widget>
		<ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/SimpleRSS/icons/key_menu_fHD.png" position="1485,949" size="80,57" alphatest="blend" />
		<eLabel text="Settings" position="1570,949" size="350,57" zPosition="1" valign="center" font="Regular;30" halign="left" foregroundColor="#00b3b3b3" backgroundColor="#1A0F0F0F" transparent="1" />
	</screen>"""

	def __init__(self, session, poller):
		self.session = session
		RSSBaseView.__init__(self, session, poller)
		if rssglobals.RESOLUTION == "HD":
			self.skin = self.skin.replace("_fHD.png", "_HD.png")
		Screen.__init__(self, session)
		self.skinName = ["RSSOverview", "RSS_Overview"]
		self.logosize = (225, 105) if rssglobals.RESOLUTION == "fHD" else (150, 70)
		self.fill_feeds()
		self["title"] = StaticText(_("Simple RSS Reader Overview"))
		self["content"] = List([])
		self["summary"] = StaticText(' '.join((str(len(self.feeds[0][0].history)), _("Entries"))))
		self["info"] = StaticText(f'{_("Feed")} 1/{len(self.feeds)}')
		self["actions"] = ActionMap(
			["ColorActions", "OkCancelActions", "DirectionActions", "MenuActions"],
			{
				"ok": self.show_current_entry,
				"cancel": self.__close,
				"menu": self.menu,
				"up": self.key_up,
				"down": self.key_down,
				"right": self.key_page_down,
				"left": self.key_page_up,
				"chminus": self.key_page_down,
				"chplus": self.key_page_up
			}, -1
		)
		linefile = join(rssglobals.PLUGINPATH, f"icons/line_{rssglobals.RESOLUTION}.png")
		self.linepix = LoadPixmap(cached=True, path=linefile) if exists(linefile) else None
		self.onLayoutFinish.append(self.__show)
		self.onClose.append(self.__close)

	def __show(self):
		self.build_skin_list()
		self.rss_poller.add_callback(self.poll_callback)
		self.setTitle(_("Simple RSS Reader"))

	def __close(self):
		self.rss_poller.remove_callback(self.poll_callback)
		self.close()

	def fill_feeds(self):  # Feedlist contains our virtual Feed and all real ones
		self.feeds = [(self.rss_poller.new_item_feed,)]  # feed collection
		self.feeds.extend([(feed,) for feed in self.rss_poller.feeds])

	def poll_callback(self, ident=None):
		print(f"[{rssglobals.MODULE_NAME}] SimpleRSS called back")
		self.fill_feeds()
		self.build_skin_list()
		self.update_info()

	def update_info(self):
		cur_idx = self["content"].index % len(self.feeds)
		curr_entry = self.feeds[cur_idx][0]
		self["info"].text = f'{_("Feed")} {cur_idx + 1}/{len(self.feeds)}'
		self["summary"].text = ' '.join((str(len(curr_entry.history)), _("Entries")))
		summary_text = curr_entry.title
		for x in self.on_changed_entry:
			x(summary_text)

	def build_skin_list(self):
		skinlist = []
		for feed in self.feeds:
			title = feed[0].title
			descr = feed[0].description
			logourl = feed[0].logo_url
			if logourl:
				logofile = join(rssglobals.TEMPPATH, url2filename(logourl))
				logopng = f'{logofile[:logofile.rfind(".")]}.png'
				if not exists(logopng):
					callInThread(download_picfile, logourl, logofile, resize=self.logosize, callback=self.refresh_pics)
			else:
				logopng = join(rssglobals.TEMPPATH, rssglobals.NEWSLOGO) if title == _("New Items") else join(rssglobals.TEMPPATH, rssglobals.NOLOGO)
			picpix = LoadPixmap(cached=True, path=logopng if exists(logopng) else join(rssglobals.TEMPPATH, rssglobals.NOLOGO))
			skinlist.append((title, descr, self.linepix, picpix))
		self["content"].updateList(skinlist)

	def refresh_pics(self):
		skinlist = []
		for feed in self.feeds:
			title = feed[0].title
			descr = feed[0].description
			logourl = feed[0].logo_url
			if logourl:
				logofile = join(rssglobals.TEMPPATH, url2filename(logourl, forcepng=True))
			else:
				logofile = join(rssglobals.TEMPPATH, rssglobals.NEWSLOGO) if title == _("New Items") else join(rssglobals.TEMPPATH, rssglobals.NOLOGO)
			picpix = LoadPixmap(cached=True, path=logofile if exists(logofile) else join(rssglobals.TEMPPATH, rssglobals.NOLOGO))
			skinlist.append((title, descr, self.linepix, picpix))
		self["content"].updateList(skinlist)

	def menu(self):
		cur_idx = self["content"].index
		possible_actions = ((_("Update Feed"), "update"), (_("Settings"), "setup"), (_("Close"), "close")) if cur_idx > 0 else ((_("Settings"), "setup"), (_("Close"), "close"))
		self.session.openWithCallback(self.menu_choice, ChoiceBox, _("What to do?"), possible_actions)

	def menu_choice(self, result):
		if result:
			if result[1] == "update":
				cur_idx = self["content"].index
				if cur_idx > 0:
					self.single_update(cur_idx - 1)
			elif result[1] == "setup":
				self.session.openWithCallback(self.poll_callback, RSSSetup, rss_poller=self.rss_poller)
			elif result[1] == "close":
				self.__close()

	def refresh(self):
		cur_idx = self["content"].index
		self.fill_feeds()
		self["content"].setIndex(cur_idx)
		self.update_info()

	def key_up(self):
		self["content"].up()
		self.update_info()

	def key_down(self):
		self["content"].down()
		self.update_info()

	def key_page_up(self):
		self["content"].pageUp()
		self.update_info()

	def key_page_down(self):
		self["content"].pageDown()
		self.update_info()

	def show_current_entry(self):
		cur_idx = self["content"].index % len(self.feeds)
		curr_entry = self.feeds[cur_idx][0]
		if curr_entry and self.rss_poller:
			self.session.openWithCallback(self.update_info, RSSFeedView, feed=curr_entry, parent=self.feeds, rss_poller=self.rss_poller, ident=cur_idx)


class RSSPoller:  # Keeps all Feed and takes care of (automatic) updates
	def __init__(self, poll=True, session=None):
		self.session = session
		self.poll_timer = eTimer()  # Timer
		self.poll_timer.callback.append(self.poll)
		self.do_poll = poll
		self.reloading = False  # this indicates we're reloading the list of feeds
		self.new_item_feed = BaseFeed("", _("New Items"), _("New Items since last Auto-Update"),)
		self.feeds = [UniversalFeed(x.uri.value, x.autoupdate.value) for x in config.plugins.simpleRSS.feed]  # Generate Feeds
		self.current_feed = 0  # Initialize Vars
		if poll:
			self.poll()

	def add_callback(self, callback):
		if callback not in rssglobals.UPDATE_CALLBACKS:
			rssglobals.UPDATE_CALLBACKS.append(callback)

	def remove_callback(self, callback):
		if callback in rssglobals.UPDATE_CALLBACKS:
			rssglobals.UPDATE_CALLBACKS.remove(callback)

	def do_callback(self, ident=None):
		for callback in rssglobals.UPDATE_CALLBACKS:
			callback(ident)

	def error(self, error=""):
		print(f"[{rssglobals.MODULE_NAME}] failed to fetch feed: {str(error)}")
		self.next_feed()  # Assume its just a temporary failure and jump over to next feed

	def _got_page(self, ident=None, callback=False, errorback=None, data=None):
		try:  # workaround: exceptions in got_page callback were ignored
			self.got_page(data, ident)
			if callback:
				self.do_callback(ident)
		except NotImplementedError as errmsg:
			if ident:  # Don't show this error when updating in background
				AddPopup(f'{_("Sorry, this type of feed is unsupported:")}\n{errmsg}', type=MessageBox.TYPE_INFO, timeout=3)
			else:
				self.next_feed()  # We don't want to stop updating just because one feed is broken
		except Exception:
			print_exc()
			if errorback:  # Errorback given, call it (asumme we don't need do restart timer!)
				errorback()
				return
			self.next_feed()  # Assume its just a temporary failure and jump over to next feed

	def single_poll(self, feedid, errorback=None):
		callInThread(self.poll_xml, self.feeds[feedid].uri, errorback)

	def poll_xml(self, feeduri, errorback=None):
		header = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/116.0", "Accept": "text/xml"}
		if feeduri:
			try:
				feeduri = feeduri.encode("ascii", "xmlcharrefreplace").decode().replace(" ", "%20").replace("\n", "")
				response = get(feeduri, headers=header, timeout=(3.05, 6))
				response.raise_for_status()
				xmldata = response.content
				response.close()
				if xmldata:
					callFromThread(self._got_page, errorback=errorback, data=xmldata)
				else:
					print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'poll_xml': server access failed, no xml-data found.")
					if errorback:
						callFromThread(errorback, "No XML data received")
			except exceptions.RequestException as err:
				print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'poll_xml': '{str(err)}'")
				if errorback:
					callFromThread(errorback, str(err))
		else:
			print(f"[{rssglobals.MODULE_NAME}] ERROR in module 'poll_xml': missing link.")
			if errorback:
				callFromThread(errorback, "Missing feed URL")

	def got_page(self, data, ident=None):
		feed = fromstring(data.decode())
		if ident:  # For Single-Polling
			self.feeds[ident].got_feed(feed)
			print(f"[{rssglobals.MODULE_NAME}] single feed parsed...")
			return
		new_items = self.feeds[self.current_feed].got_feed(feed)
		print(f"[{rssglobals.MODULE_NAME}] feed parsed...")
		if new_items:  # Append new items to locally bound ones
			self.new_item_feed.history.extend(new_items)
		self.next_feed()  # Start Timer so we can either fetch next feed or show new_items

	def poll(self):
		if self.reloading:  # Reloading, reschedule
			print(f"[{rssglobals.MODULE_NAME}] timer triggered while reloading, rescheduling")
		elif len(self.feeds) <= self.current_feed:  # End of List
			if self.new_item_feed.history:  # New Items
				print(f"[{rssglobals.MODULE_NAME}] got new items, calling back")
				self.do_callback()
				update_notification_value = config.plugins.simpleRSS.update_notification.value  # Inform User
				session = self.session
				active_view = session is not None and isinstance(getattr(session, "current_dialog", None), RSSBaseView)
				if update_notification_value == "preview":
					RemovePopup(rssglobals.NOTIFICATIONID)
					if active_view and session is not None:
						session.open(RSSFeedView, feed=self.new_item_feed, new_items=True)
					else:
						AddNotificationWithID(rssglobals.NOTIFICATIONID, RSSFeedView, feed=self.new_item_feed, new_items=True)
				elif update_notification_value == "notification":
					message = f'{_("Received")} {len(self.new_item_feed.history)} {_("new news item(s).")}'
					if active_view and session is not None:
						session.open(MessageBox, message, type=MessageBox.TYPE_INFO, timeout=5)
					else:
						AddPopup(message, type=MessageBox.TYPE_INFO, timeout=5, id=rssglobals.NOTIFICATIONID)
				elif update_notification_value == "ticker":
					if rssglobals.TICKER_VIEW:
						rssglobals.TICKER_VIEW.display(self.new_item_feed)
					else:
						print(f"[{rssglobals.MODULE_NAME}] missing ticker instance, something is wrong with the code")
			else:  # No new Items
				print(f"[{rssglobals.MODULE_NAME}] no new items")
			self.current_feed = 0
			if self.poll_timer:
				self.poll_timer.startLongTimer(int(config.plugins.simpleRSS.interval.value) * 60)
		else:  # It's updating-time
			clear_history = self.current_feed == 0  # Assume we're cleaning history if current feed is 0
			if config.plugins.simpleRSS.update_notification.value != "none":
				notification_queue = getattr(Notifications, "notificationQueue", None)
				if notification_queue is not None:
					queued_notifications = notification_queue.queue
					current_notifications = notification_queue.current

					def handler(note):
						return (note.fnc, note.screen, note.args, note.kwargs, note.id)

					def handler_current(note):
						return (note[0].id,)
				else:
					queued_notifications = Notifications.notifications
					current_notifications = Notifications.current_notifications
					handler_current = handler = lambda note: note
				for x in current_notifications:
					if handler_current(x)[0] == rssglobals.NOTIFICATIONID:
						print(f"[{rssglobals.MODULE_NAME}] timer triggered while preview on screen, rescheduling")
				if clear_history:
					for x in queued_notifications:
						if handler(x)[4] == rssglobals.NOTIFICATIONID:
							print(f"[{rssglobals.MODULE_NAME}] wont wipe history because it was never read")
							clear_history = False
							break
			if clear_history:
				del self.new_item_feed.history[:]  # make shallow copy
			feed = self.feeds[self.current_feed]  # Feed supposed to autoupdate
			if feed.autoupdate:
				callInThread(self.poll_xml, feed.uri, self.error)
			else:  # Go to next feed
				print(f"[{rssglobals.MODULE_NAME}] passing feed sucessfully")
				self.next_feed()

	def next_feed(self):
		self.current_feed += 1
		self.poll()

	def shutdown(self):
		if self.poll_timer:
			self.poll_timer.callback.remove(self.poll)
			self.poll_timer = None
			self.do_poll = False

	def trigger_reload(self):
		self.reloading = True
		newfeeds = []
		oldfeeds = self.feeds
		found = False
		for x in config.plugins.simpleRSS.feed:
			for feed in oldfeeds:
				if x.uri.value == feed.uri:
					feed.autoupdate = x.autoupdate.value  # Update possibly different autoupdate value
					newfeeds.append(feed)  # Append to new Feeds
					oldfeeds.remove(feed)  # Remove from old Feeds
					found = True
					break
			if not found:
				newfeeds.append(UniversalFeed(x.uri.value, x.autoupdate.value))
			found = False
		self.feeds = newfeeds
		self.reloading = False
		self.poll


class ElementWrapper:  # based on https://effbot.org/zone/element-rss-wrapper.htm
	def __init__(self, element, ns=""):
		self._element = element
		self._ns = ns

	def __getattr__(self, tag):
		if tag.startswith('__'):
			raise AttributeError(tag)
		return self._element.findtext(f"{self._ns}{tag}") if self._element else _("Error when reading the feed. Does your address really refer to an RSS feed?")


class RSSEntryWrapper(ElementWrapper):
	def __getattr__(self, tag):
		if tag == "media:content":
			myl = []
			for elem in self._element.findall(f"{self._ns}enclosure"):
				myl.append((elem.get("url"), elem.get("type"), elem.get("width"), elem.get("height"), elem.get("medium")))
			return myl
		elif tag == "enclosures":
			myl = []
			for elem in self._element.findall(f"{self._ns}enclosure"):
				myl.append((elem.get("url"), elem.get("type"), elem.get("length")))
			for elem in self._element.findall(f"{self._ns}description"):  # alternative #1: search for enclosures
				if elem.text:
					res = search(r'src="(.*?)"', elem.text)  # search for 'src=', perhaps not the most elegant way but it works
					if res:
						url = res.group(1).replace(rssglobals.HTTP, rssglobals.HTTPS)
						myl.append((url, rssglobals.EXT2MIME.get(cleanup_url(url[url.rfind("."):]), "unknown"), "0"))  # create missing MIME type
					else:  # alternative #2: search for enclosures. HINT: tag '<content:encoded>' can't be found by self._element.findall()
						res = search(r'src="(.*?)"', tostring(self._element).decode())  # quick'n'dirty but it works
						if res:
							url = res.group(1).replace(rssglobals.HTTP, rssglobals.HTTPS)
							myl.append((url, rssglobals.EXT2MIME.get(cleanup_url(url[url.rfind("."):]), "unknown"), "0"))
			for elem in self._element.findall(f"{self._ns}image"):  # alternative #3: search for enclosures
				url = elem.text.replace(rssglobals.HTTP, rssglobals.HTTPS)
				myl.append((url, rssglobals.EXT2MIME.get(cleanup_url(url[url.rfind("."):]), "unknown"), "0"))  # create missing MIME type
			return myl

		elif tag == "id":
			return self._element.findtext(f"{self._ns}guid", f"{self.title}{self.link}")
		elif tag == "updated":
			tag = "lastBuildDate"
		elif tag == "summary":
			tag = "description"
		return ElementWrapper.__getattr__(self, tag)


class PEAEntryWrapper(RSSEntryWrapper):
	def __getattr__(self, tag):
		if tag == "link":
			for elem in self._element.findall(f"{self._ns}{tag}"):
				if elem.get("rel") != "enclosure":
					return elem.get("href")
			return ''
		elif tag == "enclosures":
			myl = []
			for elem in self._element.findall(f"{self._ns}link"):
				if elem.get("rel") == "enclosure":
					myl.append((elem.get("href"), elem.get("type"), elem.get("length")))
			return myl
		elif tag == "summary":
			text = self._element.findtext(f"{self._ns}summary")
			if not text:  # if we don't have a summary we use the full content instead
				elem = self._element.find(f"{self._ns}content")
				if elem is not None and elem.get('type') == "html":
					text = elem.text
			return text
		return ElementWrapper.__getattr__(self, tag)


class RSSWrapper(ElementWrapper):
	def __init__(self, channel, items, ns=""):
		self._items = items
		ElementWrapper.__init__(self, channel, ns)

	def __iter__(self):
		self.idx = 0
		self.len = len(self) - 1
		return self

	def __next__(self):
		idx = self.idx
		if idx > self.len:
			raise StopIteration
		self.idx = idx + 1
		return self[idx]

	def __len__(self):
		return len(self._items)

	def __getitem__(self, index):
		return RSSEntryWrapper(self._items[index], self._ns)


class RSS1Wrapper(RSSWrapper):
	def __init__(self, feed, ns):
		RSSWrapper.__init__(self, feed.find(f"{ns}channel"), feed.findall(f"{ns}item"), ns)

	def __getattr__(self, tag):
		if tag == 'logo':  # afaik not officially part of older rss, but can't hurt
			tag = 'image'
		return ElementWrapper.__getattr__(self, tag)


class RSS2Wrapper(RSSWrapper):
	def __init__(self, feed, ns):
		channel = feed.find("channel")
		RSSWrapper.__init__(self, channel, channel.findall("item"))

	def __getattr__(self, tag):
		if tag == 'logo':
			tag = 'image'
		return ElementWrapper.__getattr__(self, tag)


class PEAWrapper(RSSWrapper):
	def __init__(self, feed, ns):
		_ns = feed.tag[:feed.tag.index("}") + 1]
		RSSWrapper.__init__(self, feed, feed.findall(f"{_ns}entry"), _ns)

	def __getitem__(self, index):
		return PEAEntryWrapper(self._items[index], self._ns)

	def __getattr__(self, tag):
		if tag == "description":
			tag = "subtitle"
		return ElementWrapper.__getattr__(self, tag)


class BaseFeed:  # Base-class for all Feeds. Initializes needed Elements.
	MAX_HISTORY_ELEMENTS = 100

	def __init__(self, uri, title="", description=""):
		self.uri = uri  # Initialize
		self.title = title or uri
		self.description = description or _("trying to download the feed...")
		self.logo_url = ""
		self.history = []

	def __str__(self):
		return "<{self.__class__}, \"{self.title}\", \"{self.description}\", {self.history} items>"


class UniversalFeed(BaseFeed):  # Feed which can handle rdf, rss and atom feeds utilizing abstraction wrappers.
	def __init__(self, uri, autoupdate, sync=False):
		BaseFeed.__init__(self, uri)
		self.autoupdate = autoupdate  # Set Autoupdate
		self.sync = sync  # Is this a synced feed?
		self.last_update = None  # Initialize
		self.last_idents = set()
		self.wrapper = None
		self.ns = ""

	def got_wrapper(self, wrapper):
		updated = wrapper.updated
		if updated and self.last_update == updated:
			return []
		idx = 0
		idents = self.last_idents
		for item in wrapper:
			title = strip(item.title)  # Try to read title, continue if none found
			if not title:
				continue
			ident = item.id  # Try to read id, continue if none found (invalid feed or internal error) or to be excluded
			if not ident or ident in idents:
				continue
			link = item.link  # Link
			summary = strip_readable(item.summary or "")   # Try to read summary, empty if none
			self.history.insert(idx, (title, link, summary, item.enclosures))  # Update Lists
			idents.add(ident)
			idx += 1
		del self.history[self.MAX_HISTORY_ELEMENTS:]  # Eventually cut history
		return self.history[:idx]

	def got_feed(self, feed):  # select wrapping method
		if self.wrapper:
			wrapper = self.wrapper(feed, self.ns)
		else:
			if feed.tag == "rss":
				self.wrapper = RSS2Wrapper
			elif feed.tag.startswith(rssglobals.NS_RDF):
				self.ns = rssglobals.NS_RDF
				self.wrapper = RSS1Wrapper
			elif feed.tag.startswith(rssglobals.NS_RSS_09):
				self.ns = rssglobals.NS_RSS_09
				self.wrapper = RSS1Wrapper
			elif feed.tag.startswith(rssglobals.NS_RSS_10):
				self.ns = rssglobals.NS_RSS_10
				self.wrapper = RSS1Wrapper
			elif feed.tag.endswith("feed"):
				self.wrapper = PEAWrapper
			else:
				raise NotImplementedError(f'Unsupported Feed: {feed.tag}')
			wrapper = self.wrapper(feed, self.ns)
			title = strip(wrapper.title) or ""
			self.title = title[title.find("-") + 1:].strip()  # remove leading "-"
			self.description = strip_readable(wrapper.description) or ""
			for child in feed.findall("channel"):  # perhaps not the most elegant way but it works
				image = child.find("image")
				self.logo_url = image.find("url").text if image else ""
		return self.got_wrapper(wrapper)


RSS_TickerView = RSSTickerView
RSS_Setup = RSSSetup
RSS_Summary = RSSSummary
RSS_EntryView = RSSEntryView
RSS_FeedView = RSSFeedView
RSS_Overview = RSSOverview
