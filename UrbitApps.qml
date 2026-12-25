import QtQuick
import QtQuick.Controls.impl as Impl
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Super+U: your Urbit ships' apps, laid out like Omarchy's own app grid
// (shell/plugins/dock/AppGrid.qml) and themed by the same [menu] tokens.
// One tab per ship: Tab / Shift+Tab switch ships, typing narrows, arrows move,
// Enter opens. The list is ~/.local/state/urbit-layer/ui.json, written by
// `urbit_layer.py sync`; opening an app is `urbit_layer.py open PROFILE DESK`.
Item {
  id: root

  // Injected by omarchy-shell.
  property var shell: null
  property var manifest: null

  property bool opened: false
  property bool syncing: false
  property string filterText: ""
  property int selectedIndex: 0
  property int shipIndex: 0
  property var ships: []
  property var apps: []
  property bool loaded: false
  property bool fleetEnabled: false
  property bool desktopEnabled: true

  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/urbit-layer"
  readonly property string script: decodeURIComponent(String(Qt.resolvedUrl("urbit_layer.py")).replace(/^file:\/\//, ""))
  readonly property var ship: shipIndex < ships.length ? ships[shipIndex] : null

  // After the ship tabs: Lab, then Setup. Neither is a ship profile.
  readonly property bool inLab: shipIndex === ships.length
  readonly property string launcher: script.slice(0, script.lastIndexOf("/") + 1) + "launch.py"
  readonly property string labHelper: script.slice(0, script.lastIndexOf("/") + 1) + "lab.py"
  property var labNames: []
  property string bench: ""
  property string labPower: ""
  property bool labPartial: false  // only Stop makes sense until both ships run
  property string labMessage: ""
  // Ship actions run detached and report through private files, so closing the menu
  // cannot stop them. These hold only what the menu currently shows of that.
  property var labPress: null      // the press waiting for its job: {id, at}
  property string labJobId: ""     // the job seen running
  property string labStage: ""     // what is running; empty when nothing is
  property string labNotice: ""    // why the last action failed
  property bool labInterrupted: false
  property bool labFresh: false    // ship status is needed once nothing is running
  property string labAsk: ""       // the question on screen: "stop", "preview" or none
  property real labAskAt: 0
  property bool labReady: false
  property string labReason: ""
  property string labBuilt: ""     // the tools last shown, to rebuild only on change
  readonly property bool labBusy: labPress !== null || labStage !== ""
  property string savedFilter: ""
  property int savedIndex: 0
  readonly property var labItems: labTools()

  // Only a layout key is persisted. The private identity registry is never rewritten.
  readonly property var styles: ["native", "illustrated", "manual"]
  property string layout: "native"
  property bool choosing: false
  property var identities: ({})
  property bool saveError: false
  readonly property bool manual: layout === "manual"
  readonly property bool nativeView: layout === "native"
  readonly property bool side: !nativeView && gridWidth >= Style.space(520)
  readonly property int rail: side ? Math.round(gridWidth * 0.30) : 0
  readonly property int available: gridWidth - rail
  readonly property var identity: ship && Object.prototype.hasOwnProperty.call(identities,ship.ship) ? identities[ship.ship] : null
  readonly property string sigil: identity && /^~[a-z]{3,6}(-[a-z]{6})*$/.test(ship.ship) ? "file://" + stateDir + "/identity/" + ship.ship + ".png" : ""
  readonly property string plate: inLab ? "plate-lab" : !ship ? "plate-2" : identity === "wire" ? "plate-1" : "plate-0"
  readonly property color ink: Commons.Color.menu.text
  readonly property color paper: Commons.Color.menu.background
  readonly property color rule: Util.alpha(ink, 0.24)
  readonly property var bitmaps: ["groups","glurff","grubbery","hawk","hawk-s3","noltbook","pals","webterm","trunk","planet-picker","connect","sync","doctor","appearance"]
  readonly property int maxColumns: 5
  property bool headerFocus: false
  readonly property int cellGutter: Style.spacing.sm
  readonly property int iconSize: Style.space(manual ? 24 : 32)
  readonly property int cellHeight: Style.space(choosing ? 60 : manual ? 52 : nativeView ? 104 : 84)
  readonly property int countHere: ship ? ship.apps.length : inLab ? labItems.length : choosing ? 3 : 3 + Number(fleetEnabled) + Number(desktopEnabled)
  readonly property int columns: choosing ? 1 : Math.max(1, Math.min(manual ? 2 : nativeView ? maxColumns : 3, Math.floor(available/Style.space(manual ? 172 : 110))))
  readonly property int stride: Math.max(1, Math.ceil(countHere / Math.max(1, Math.ceil(countHere / columns))))
  readonly property int pitch: Math.floor(available / stride)
  readonly property int borderWidth: Math.max(1, Style.space(manual ? 1 : 2))
  readonly property int contentMargin: Style.spacing.panelPadding
  readonly property int inset: contentMargin + borderWidth
  readonly property int headerHeight: Style.space(34)
  readonly property int tabHeight: Style.space(34)
  readonly property int sectionSpacing: Style.space(12)
  readonly property int screenMargin: Style.space(32)
  readonly property int cardWidth: Math.min(panel.width - screenMargin * 2, Style.space(648))
  readonly property int gridWidth: Math.max(1,cardWidth - inset * 2)
  readonly property int cardHeight: Math.min(panel.height - screenMargin * 2,
    inset * 2 + headerHeight + tabHeight + sectionSpacing * 2 + Style.space(manual ? 260 : nativeView ? 208 : 252))

  FileView {
    id: preference
    path: root.stateDir + "/appearance.txt"
    printErrors: false
    atomicWrites: true
    onLoaded: {
      const value = text().trim()
      if (root.styles.includes(value)) root.layout = value
    }
    onSaveFailed: root.saveError = true
  }
  FileView {
    path: root.stateDir + "/identity/plates.json"
    printErrors: false
    onLoaded: {
      try { root.identities = JSON.parse(text()) || {} } catch (_) { root.identities = {} }
    }
  }
  function appearance(show) {
    choosing = show
    setFilter("")
    selectedIndex = show ? styles.indexOf(layout) : apps.findIndex(app => app.desk === "appearance")
    grid.positionViewAtIndex(selectedIndex, GridView.Contain)
  }

  function open(payloadJson) {
    root.bench = ""
    labReset()
    root.choosing = false
    root.filterText = ""
    root.selectedIndex = 0
    root.headerFocus = false
    root.shipIndex = root.ships.length ? 0 : 1
    uiFile.reload()
    root.rebuild()
    root.opened = true
    Qt.callLater(function() { keyCatcher.forceActiveFocus() })
  }

  function close() {
    root.opened = false
  }

  function dismiss() {
    root.opened = false
    if (root.shell && typeof root.shell.hide === "function")
      root.shell.hide((root.manifest && root.manifest.id) || "berman.urbit")
  }

  function toggle() {
    if (root.opened) root.dismiss()
    else root.open("{}")
  }

  function load(text) {
    var data = null
    try { data = JSON.parse(text || "{}") } catch (e) { data = null }
    const current = root.ship ? root.ship.profile : null
    const utility = root.loaded && !root.ship && root.opened
    const wasLab = root.inLab
    root.fleetEnabled = !!data && data.fleet === true
    root.desktopEnabled = !data || data.desktop !== false
    root.ships = data && Array.isArray(data.ships) ? data.ships : []
    const index = root.ships.findIndex(s => s.profile === current)
    // Never transfer a pending Enter to another identity on partial sync.
    if (root.opened && current && index < 0) {
      root.headerFocus = true
      root.setShip(root.ships.length + 1) // neutral Setup tab, not another ship
    } else if (utility) {
      root.shipIndex = root.ships.length + (wasLab ? 0 : 1)
    } else {
      root.shipIndex = root.ships.length ? Math.max(0, index) : 1
    }
    root.loaded = true
    root.syncing = false
    root.rebuild()
  }

  // Only read-only probes may be coalesced. Presses that write are never queued.
  function finishStatus(data) {
    if (!root.inLab || root.labBusy || !labStatus.wanted) return
    if (labStatus.again) {
      Qt.callLater(() => {
        if (labStatus.wanted && labStatus.again && root.inLab && !root.labBusy)
          labRequest("summary")
      })
      return
    }
    if (labStatus.command[labStatus.command.length - 1] !== (root.bench || "ready")) return
    labStatus.wanted = false
    if (root.bench) {
      root.labMessage = root.labNotice || data.message || "Status unavailable · try again"
      root.labPower = data.power || ""
      root.labPartial = data.partial === true
    } else {
      root.labReady = data.ready === true
      root.labReason = root.labReady ? "" : data.message || "Omabit unavailable"
      root.labMessage = root.labReason
    }
    root.labRefresh()
  }

  // Reads ship status for a project, or whether Omabit is ready when none is open.
  function labRequest(action) {
    const argv = ["/usr/bin/python3", "-IB", root.labHelper, "menu"]
    if (action === "names") {
      if (labJob.running) return
      labJob.command = argv.concat("names")
      labJob.running = true
      return
    }
    const target = root.bench ? ["summary", root.bench] : ["ready"]
    if (root.bench) root.labMessage = root.labNotice || "Checking ships…"
    if (labStatus.running) {
      if (!labStatus.wanted || labStatus.command[labStatus.command.length - 1] !== target[target.length - 1])
        labStatus.again = true
      labStatus.wanted = true
      return
    }
    labStatus.again = false
    labStatus.wanted = true
    labStatus.command = ["/usr/bin/timeout", "-k", "2s", "15s"].concat(argv, target)
    labStatus.running = true
  }

  // Local files only. Tells a running job from an interrupted one without asking Omabit.
  function labWatch() {
    if (!root.inLab || labPeek.running) return
    labPeek.command = ["/usr/bin/python3", "-IB", root.labHelper, "menu", "peek"].concat(root.bench ? [root.bench] : [])
    labPeek.running = true
  }

  function labSeen(data) {
    if (!root.inLab) return
    if (!root.bench) {
      const names = Object.keys(data.working || {})
      root.labMessage = names.length ? names.map(name => name + " · " + data.working[name]).join(", ") : root.labReason
      return
    }
    if (data.name !== root.bench) {
      Qt.callLater(labWatch)
      return
    }
    if (data.busy) {
      root.labStage = data.stage || "Working"
      root.labJobId = data.job ? String(data.id || "") : ""
      root.labInterrupted = false
      root.labAsk = ""
      root.labFresh = false
      root.labNotice = ""
      root.labMessage = root.labStage + "…"
      labStatus.wanted = false
      root.labRefresh()
      return
    }
    const mine = root.labPress ? root.labPress.id : root.labJobId
    if (root.labPress && data.id !== mine) {
      // The helper has not started yet. Give up waiting eventually, but do not press again.
      if (Date.now() - root.labPress.at < 10000) return
      root.labNotice = "Did not start · try again"
      root.labFresh = true
    }
    const ended = root.labBusy
    const result = data.result || null
    root.labPress = null
    root.labStage = ""
    root.labJobId = ""
    root.labInterrupted = data.interrupted === true
    if (ended && mine && data.id === mine && result) {
      root.labNotice = result.ok ? "" : result.message || "Unavailable"
      root.labPower = result.power || ""
      root.labPartial = result.partial === true
      root.labMessage = result.message || ""
      root.labFresh = !result.power
      if (result.launched) {
        root.dismiss()
        return
      }
    } else if (ended) {
      root.labPower = ""
      root.labFresh = true
    } else if (root.labFresh && result && !result.ok && data.recent) {
      root.labNotice = result.message || ""
    }
    if (root.labInterrupted) {
      labStatus.wanted = false
      root.labFresh = false
      root.labPower = ""
      root.labAsk = ""
      root.labMessage = root.labNotice || "Interrupted · choose Recover"
    } else if (root.labFresh) {
      root.labFresh = false
      labRequest("summary")
    }
    root.labRefresh()
  }

  function labStart(action) {
    const id = Date.now() + "-" + Math.random().toString(36).slice(2)
    labStatus.wanted = false
    root.labFresh = false
    root.labNotice = ""
    root.labPress = {id: id, at: Date.now()}
    root.labMessage = ({"preview-zod":"Opening as ~zod…", "preview-nec":"Opening as ~nec…", push:"Checking project…", up:"Starting ships…",
                        stop:"Stopping ships…", recover:"Reading receipt…"})[action]
    Quickshell.execDetached(["/usr/bin/python3", "-IB", root.labHelper, "menu", action, root.bench, id])
  }

  function labReset() {
    labStatus.wanted = false
    root.labPress = null
    root.labJobId = ""
    root.labStage = ""
    root.labNotice = ""
    root.labPower = ""
    root.labMessage = ""
    root.labInterrupted = false
    root.labAsk = ""
    root.labFresh = root.bench !== ""
  }

  // Keep the same tool selected. If it is gone or now means something else, disarm Enter.
  function labRefresh() {
    if (JSON.stringify(root.labItems) === root.labBuilt) return
    const before = root.apps[root.selectedIndex]
    root.rebuild()
    if (!before) return
    const index = root.apps.findIndex(app => app.desk === before.desk && app.title === before.title)
    if (index < 0) root.headerFocus = true
    else root.selectedIndex = index
    grid.positionViewAtIndex(root.selectedIndex, GridView.Contain)
  }

  function labFocus(desk) {
    root.setFilter("")
    root.selectedIndex = Math.max(0, root.apps.findIndex(app => app.desk === desk))
    grid.positionViewAtIndex(root.selectedIndex, GridView.Contain)
  }

  function labUse(tool) {
    if (tool.off) {
      // Say why, and forget the press.
      if (root.bench && !root.labBusy && !root.labInterrupted && root.labPower === "up")
        root.labMessage = "Start the ships first"
      else if (!root.bench) {
        root.labMessage = labStatus.wanted ? "Checking Omabit…" : root.labReason
        if (!labStatus.wanted) labRequest("ready")
      }
    } else if (tool.desk === "keep") {
      labUnask()
    } else if (tool.desk === "halt") {
      // The second half of a double-click must not confirm.
      if (Date.now() - root.labAskAt < 600) return
      root.labAsk = ""
      labStart("stop")
      labFocus("power")
    } else if (tool.desk === "power" && root.labPower === "stop") {
      root.labAsk = "stop"
      root.labAskAt = Date.now()
      labFocus("keep")
    } else if (tool.desk === "preview") {
      root.labAsk = "preview"
      labFocus("preview-zod")
    } else if (tool.desk.startsWith("preview-")) {
      root.labAsk = ""
      labStart(tool.desk)
      labFocus("preview")
    } else if (tool.desk === "status") {
      root.labNotice = ""
      labRequest("summary")
      labFocus("status")
    } else {
      labStart(tool.desk === "power" ? "up" : tool.desk)
      labFocus(tool.desk)
    }
  }

  // Leave a question without answering it.
  function labUnask() {
    const from = root.labAsk === "stop" ? "power" : "preview"
    root.labAsk = ""
    labFocus(from)
  }

  function labBack() {
    root.bench = ""
    labReset()
    root.labMessage = root.labReason
    root.filterText = root.savedFilter
    root.selectedIndex = root.savedIndex
    root.rebuild()
    select(0)
    if (!root.labReady) labRequest("ready")
    labWatch()
  }

  function labTools() {
    if (root.bench && root.labAsk === "stop") return [
      {desk:"keep", title:"Keep running"}, {desk:"halt", title:"Stop both ships"}
    ]
    if (root.bench && root.labAsk === "preview") return [
      {desk:"preview-zod", title:"Preview ~zod"}, {desk:"preview-nec", title:"Preview ~nec"}
    ]
    const idle = !root.labBusy && !root.labInterrupted
    if (root.bench) return [
      {desk:"agent", title:"Agent"}, {desk:"edit", title:"Edit"}, {desk:"review", title:"Review"},
      {desk:"push", title:"Push", off:!idle || root.labPower !== "stop" || root.labPartial},
      {desk:"preview", title:"Preview", off:!idle || root.labPower !== "stop" || root.labPartial},
      {desk:"power", title:root.labPower === "up" ? "Start ships" : "Stop ships", off:!idle || !root.labPower},
      root.labInterrupted ? {desk:"recover", title:"Recover", off:root.labBusy}
                          : {desk:"status", title:"Check status", off:root.labBusy}
    ]
    return (root.labNames || []).map(name => ({desk:"app", title:name})).concat([
      {desk:"new", title:"New app", off:!root.labReady}, {desk:"omabit", title:"Omabit setup"}
    ])
  }

  function bitmap(desk) {
    const shared = ({keep:"lab-open", halt:"lab-power", status:"doctor", recover:"sync",
                     preview:"lab-open", "preview-zod":"lab-open", "preview-nec":"lab-open"})[desk]
    if (root.inLab && shared) return shared
    if (root.inLab && root.labItems.some(tool => tool.desk === desk)) return "lab-" + desk
    return root.bitmaps.includes(desk) ? desk : "other"
  }

  function rebuild() {
    pointerGate.reset()
    Qt.callLater(function() {
      if (root.ship) shipTabs.positionViewAtIndex(root.shipIndex, ListView.Contain)
    })
    var list
    if (root.ship) {
      list = Array.isArray(root.ship.apps) ? root.ship.apps : []
    } else if (root.inLab) {
      list = root.labItems
      root.labBuilt = JSON.stringify(list)
    } else if (root.choosing) {
      list = [
        {desk:"native", title:"Native"},
        {desk:"illustrated", title:"Illustrated"},
        {desk:"manual", title:"Field Manual"}
      ]
    } else {
      list = [
        {desk:"connect", title:"Connect via Omabit", glyph:"\u{F033E}"},
        {desk:"sync", title:root.syncing ? "Syncing…" : "Sync apps", glyph:"\u{F04E6}"},
        {desk:"doctor", title:"Diagnostics"},
        {desk:"appearance", title:"Appearance"}
      ]
      if (!root.desktopEnabled) list.shift()
      if (root.fleetEnabled)
        list.push({desk:"fleet", title:strings.t("fleet.connections", "Fleet connections")})
    }
    var needle = root.filterText.toLowerCase()
    if (needle) {
      list = list.filter(function(app) {
        return String(app.title).toLowerCase().indexOf(needle) !== -1 || String(app.desk).indexOf(needle) !== -1
      })
    }
    root.apps = list
    root.selectedIndex = Math.max(0, Math.min(root.selectedIndex, list.length - 1))
    grid.positionViewAtBeginning()
  }

  function setShip(index) {
    var count = root.ships.length + 2
    root.shipIndex = (index + count) % count
    root.bench = ""
    labReset()
    if (root.inLab) {
      root.labMessage = root.labReason
      labRequest("names")
      labRequest("ready")
      labWatch()
    }
    root.choosing = false
    root.filterText = ""
    root.selectedIndex = 0
    root.rebuild()
  }

  function setFilter(text) {
    root.headerFocus = false
    root.filterText = text
    root.selectedIndex = 0
    root.rebuild()
  }

  function select(delta) {
    if (root.apps.length === 0) return
    pointerGate.reset()
    root.selectedIndex = Math.max(0, Math.min(root.apps.length - 1, root.selectedIndex + delta))
    grid.positionViewAtIndex(root.selectedIndex, GridView.Contain)
  }

  function launch(index) {
    if (root.headerFocus) return
    var app = root.apps[index]
    if (!app) return
    if (root.inLab) {
      const tool = root.labItems.find(t => t.desk === app.desk && t.title === app.title)
      if (!tool) return
      if (tool.off) {
        labUse(tool)
        return
      }
      if (app.desk === "omabit") {
        root.dismiss()
        Quickshell.execDetached(["omarchy-shell", "thelifeandtimes.omabit.monitor", "setup"])
      } else if (app.desk === "new") {
        root.dismiss()
        Quickshell.execDetached(["omarchy-launch-terminal", "--dir=" + Quickshell.env("HOME"),
                                "--", "/usr/bin/python3", "-IB", root.labHelper, "create"])
      } else if (app.desk === "app") {
        root.savedFilter = root.filterText
        root.savedIndex = index
        root.bench = app.title
        labReset()
        root.labMessage = "Checking ships…"
        setFilter("")
        labWatch()
      } else if (root.bench && ["agent", "edit", "review"].includes(app.desk)) {
        const argv = ["/usr/bin/python3", "-IB", root.labHelper, "menu", app.desk, root.bench]
        root.dismiss()
        Quickshell.execDetached(argv)
      } else if (root.bench) {
        labUse(tool)
      }
      return
    }
    if (!root.ship) {
      if (root.choosing) {
        if (!root.styles.includes(app.desk)) return
        root.layout = app.desk
        root.saveError = false
        preference.setText(app.desk + "\n")
        root.setShip(root.ships.length ? 0 : 1)
      } else if (app.desk === "appearance") {
        root.appearance(true)
      } else if (app.desk === "fleet") {
        root.dismiss()
        Quickshell.execDetached(["omarchy-shell", "thelifeandtimes.omabit.monitor", "applications", "berman.urbit"])
      } else if (app.desk === "connect") {
        Quickshell.execDetached(["/usr/bin/python3", "-IB", root.script.slice(0, root.script.lastIndexOf("/") + 1) + "connect.py"])
        root.dismiss()
      } else if (!root.syncing) root.run(app.desk)
      return
    }
    var profile = String(root.ship.profile)
    Quickshell.execDetached(["/usr/bin/env", "python3", root.launcher, "open", profile, String(app.desk)])
    root.dismiss()
  }

  function run(command) {
    if (command === "sync") { root.syncing = true; root.rebuild() }
    Quickshell.execDetached(["/usr/bin/env", "python3", root.script, command, "--notify"])
  }

  Process {
    id: labStatus
    property bool wanted: false
    property bool again: false
    stdout: StdioCollector {
      onStreamFinished: {
        let data = {}
        try { data = JSON.parse(text) } catch (e) {}
        root.finishStatus(data || {})
      }
    }
  }

  Process {
    id: labPeek
    stdout: StdioCollector {
      onStreamFinished: {
        let data = null
        try { data = JSON.parse(text) } catch (e) {}
        if (data) root.labSeen(data)
      }
    }
  }

  Timer {
    interval: 1000
    repeat: true
    running: root.opened && root.inLab
    onTriggered: labWatch()
  }

  Process {
    id: labJob
    stdout: StdioCollector {
      onStreamFinished: {
        let data = {}
        try { data = JSON.parse(text) } catch (e) {}
        const names = Array.isArray(data.names) ? data.names : []
        if (root.inLab && !root.bench && root.labNames.length && JSON.stringify(names) !== JSON.stringify(root.labNames)) root.headerFocus = true
        root.labNames = names
        if (root.inLab && !root.bench) root.rebuild()
      }
    }
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  FileView {
    id: uiFile
    path: root.stateDir + "/ui.json"
    watchChanges: true
    printErrors: false
    onLoaded: root.load(text())
    onFileChanged: reload()
    onLoadFailed: root.load("")
  }

  PointerMoveGate {
    id: pointerGate
    referenceItem: card
  }

  OverlayWindow {
    id: panel
    shown: root.opened
    WlrLayershell.namespace: "omarchy-urbit"

    Rectangle {
      anchors.fill: parent
      color: Commons.Color.menu.scrim
    }

    MouseArea {
      anchors.fill: parent
      acceptedButtons: Qt.LeftButton | Qt.RightButton
      onClicked: root.dismiss()
    }

    BorderSurface {
      id: card
      width: root.cardWidth
      height: root.cardHeight
      anchors.centerIn: parent
      radius: 0
      color: Commons.Color.menu.background
      borderSpec: Border.surfaceSpec("menu", "border", Commons.Color.menu.border, root.borderWidth)
      padding: root.contentMargin

      MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
      }

      Item {
        id: keyCatcher
        anchors.fill: parent
        focus: true

        Keys.priority: Keys.BeforeItem
        Keys.onPressed: function(event) {
          if (event.key === Qt.Key_Escape) {
            if (root.filterText) root.setFilter("")
            else if (root.inLab && root.labAsk) labUnask()
            else if (root.inLab && root.bench) labBack()
            else if (root.choosing) root.appearance(false)
            else root.dismiss()
          } else if (!root.filterText && event.modifiers === Qt.NoModifier && event.key >= Qt.Key_1 && event.key <= Qt.Key_2 && event.key - Qt.Key_1 < root.ships.length) {
            root.headerFocus = false
            root.setShip(event.key - Qt.Key_1)
          } else if (event.key === Qt.Key_Tab) {
            root.headerFocus = false
            root.setShip(root.shipIndex + 1)
          } else if (event.key === Qt.Key_Backtab) {
            root.headerFocus = false
            root.setShip(root.shipIndex - 1)
          } else if (Util.editsFilter(event, root.filterText)) {
            root.setFilter(Util.editedFilter(event, root.filterText))
          } else if (Util.readingKey(event) === Qt.Key_Left) {
            if (root.headerFocus) root.setShip(root.shipIndex - 1)
            else root.select(-1)
          } else if (Util.readingKey(event) === Qt.Key_Right) {
            if (root.headerFocus) root.setShip(root.shipIndex + 1)
            else root.select(1)
          } else if (event.key === Qt.Key_Up) {
            if (root.selectedIndex < root.stride) root.headerFocus = true
            else root.select(-root.stride)
          } else if (event.key === Qt.Key_Down) {
            if (root.headerFocus) root.headerFocus = false
            else root.select(root.stride)
          } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (root.headerFocus) root.headerFocus = false
            else root.launch(root.selectedIndex)
          } else if (event.text && event.text.length === 1 && event.text.charCodeAt(0) >= 32 && event.text.charCodeAt(0) !== 127) {
            root.setFilter(root.filterText + event.text)
          } else {
            return
          }
          event.accepted = true
        }
      }

      Rectangle {
        anchors.fill: parent
        anchors.margins: 4
        visible: root.manual
        color: "transparent"
        border.color: root.ink
      }
      Column {
        width: root.gridWidth
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: card.contentTopInset
        anchors.bottomMargin: card.contentBottomInset
        spacing: root.sectionSpacing
        Item {
          width: parent.width
          height: root.tabHeight
          Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: root.manual ? root.ink : root.rule }
          ListView {
            id: shipTabs
            anchors.left: parent.left
            anchors.right: setupTabs.left
            anchors.rightMargin: Style.spacing.sm
            height: parent.height
            clip: true
            orientation: ListView.Horizontal
            boundsBehavior: Flickable.StopAtBounds
            spacing: Style.space(9)
            header: Impl.IconImage {
              anchors.verticalCenter: parent.verticalCenter
              visible: !root.side && root.sigil !== "" && status === Image.Ready
              width: visible ? Style.space(24) : 0; height: width
              source: root.sigil
              color: root.ink
            }
            model: root.ships
            delegate: Chip {
              required property var modelData
              required property int index
              glyph: index < 2 ? String(index + 1) : ""
              readonly property bool duplicate: !!modelData.status && root.ships.some(
                other => other.ship === modelData.ship && other.profile !== modelData.profile)
              text: (duplicate ? modelData.profile.slice(-6) + "  " : "") + String(modelData.label || modelData.ship)
              active: index === root.shipIndex
              onClicked: { root.headerFocus = false; root.setShip(index) }
            }
          }
          Row {
            id: setupTabs
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: Style.space(12)
            Chip {
              active: root.inLab
              text: strings.t("lab.tab", "Lab")
              onClicked: { root.headerFocus = false; root.setShip(root.ships.length) }
            }
            Chip {
              active: !root.ship && !root.inLab
              text: "Setup"
              onClicked: { root.headerFocus = false; root.setShip(root.ships.length + 1) }
            }
          }
        }
        Item {
          width: parent.width
          height: parent.height - root.tabHeight - root.sectionSpacing
          Item {
            visible: root.side
            width: Math.max(0, root.rail - root.sectionSpacing)
            height: parent.height
            Rectangle { width: 1; height: parent.height; anchors.right: parent.right; color: root.manual ? root.ink : root.rule }
            Column {
              anchors.centerIn: parent
              anchors.horizontalCenterOffset: -Style.space(5)
              spacing: Style.space(12)
              Impl.IconImage {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.max(1,Math.min(root.rail - Style.space(28), Math.floor((parent.parent.height-Style.space(86))*184/216)))
                height: Math.round(width*216/184)
                smooth: false
                source: root.side ? Qt.resolvedUrl("art/"+root.plate+".png") : ""
                color: root.ink
              }
              Impl.IconImage {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.side && root.sigil !== "" && status === Image.Ready
                width: Style.space(root.manual ? 48 : 42); height: width
                source: root.sigil
                color: root.ink
              }
              Text {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.manual
                text: "FIG. " + String(root.shipIndex+1).padStart(2,"0") + "  /  " + (root.ship ? "PLANET" : root.inLab ? "LAB" : "SETUP")
                color: root.ink
                font.family: Style.font.menuFamily
                font.pixelSize: Style.space(11)
                font.letterSpacing: 1
              }
            }
          }
          Rectangle {
            x: root.rail
            width: root.available
            height: root.headerHeight
            color: root.manual ? "transparent" : Util.alpha(root.ink,0.06)
            border.width: root.manual ? 1 : 0
            border.color: root.ink
            Text {
              anchors.fill: parent
              anchors.leftMargin: Style.space(12)
              anchors.rightMargin: Style.space(84)
              verticalAlignment: Text.AlignVCenter
              font.family: Style.font.menuFamily
              font.pixelSize: Style.font.body
              color: root.ink
              textFormat: Text.PlainText
              opacity: root.filterText ? 1 : 0.74
              text: root.saveError ? "Could not save appearance" : root.filterText || (root.ship && root.ship.status ? root.ship.label : root.choosing ? "Appearance" : root.inLab ? (root.bench ? root.bench + " · " + root.labMessage : root.labMessage || "Search Lab") : "\u{F0349}  Search " + (root.ship ? "apps" : "setup"))
              elide: Text.ElideRight
            }
            Text {
              anchors.right: parent.right; anchors.rightMargin: Style.space(10)
              anchors.verticalCenter: parent.verticalCenter
              text: root.filterText ? "Esc clear" : (root.choosing || root.bench) ? "Esc back" : "Tab ⇥"
              color: root.ink; opacity: 0.72
              font.family: Style.font.menuFamily; font.pixelSize: Style.space(11)
            }
          }
          GridView {
            id: grid
            objectName: "urbitAppGrid"
            x: root.rail
            width: root.available
            readonly property int room: Math.max(1,parent.height-root.headerHeight-root.sectionSpacing)
            height: Math.min(room, Math.max(1,Math.ceil(root.apps.length/root.stride))*root.cellHeight)
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Math.floor((room-height)/2)
            model: root.apps
            clip: true
            cellWidth: root.pitch
            cellHeight: root.cellHeight
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
              id: cell
              required property int index
              required property var modelData
              readonly property bool selected: !root.headerFocus && index === root.selectedIndex
              readonly property bool horizontal: root.manual || root.choosing
              readonly property color tint: !selected ? root.ink : root.manual ? root.paper : Commons.Color.menu.selectedText
              width: root.pitch; height: root.cellHeight
              Rectangle {
                anchors.fill: parent; anchors.margins: 2
                color: !cell.selected ? "transparent" : root.manual ? root.ink : Commons.Color.menu.selectedBackground
                border.width: cell.selected && !root.manual ? 1 : 0
                border.color: cell.tint
              }
              Impl.IconImage {
                id: icon
                visible: !root.choosing
                opacity: cell.modelData.off ? 0.4 : 1
                x: cell.horizontal ? Style.space(14) : Math.floor((cell.width-width)/2)
                y: cell.horizontal ? Math.floor((cell.height-height)/2) : Math.floor((cell.height-height-Style.space(26))/2)
                width: root.iconSize; height: width
                color: cell.tint
                smooth: false
                source: Qt.resolvedUrl("art/" + root.bitmap(cell.modelData.desk) + "-32.png")
              }
              Text {
                x: !cell.horizontal ? 3 : root.choosing ? Style.space(18) : icon.x + icon.width + Style.space(12)
                y: cell.horizontal ? 0 : icon.y + icon.height + Style.space(6)
                width: cell.width-x-4
                height: cell.height-y
                textFormat: Text.PlainText
                opacity: cell.modelData.off ? 0.4 : 1
                text: String(cell.modelData.title || cell.modelData.desk) + (root.choosing && root.layout === cell.modelData.desk ? "   ✓" : "")
                color: cell.tint
                font.family: Style.font.menuFamily
                font.pixelSize: Style.font.body
                horizontalAlignment: cell.horizontal ? Text.AlignLeft : Text.AlignHCenter
                verticalAlignment: cell.horizontal ? Text.AlignVCenter : Text.AlignTop
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
              }
              MouseArea {
                id: cellMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onPositionChanged: function(mouse) {
                  if (pointerGate.moved(cellMouse, mouse)) { root.headerFocus = false; root.selectedIndex = cell.index }
                }
                onClicked: { root.headerFocus = false; root.launch(cell.index) }
              }
            }
          }

          Text {
            anchors.centerIn: grid
            width: grid.width - root.contentMargin * 2
            visible: root.loaded && root.apps.length === 0
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: root.filterText
              ? root.inLab ? strings.t("lab.noMatch", "No matching apps") : strings.t("noMatch", "No apps match “%1”").arg(root.filterText)
              : root.ship && root.ship.status === "route" ? strings.t("fleet.route", "Check Ship URLs in Omabit, then sync.")
              : root.ship && root.ship.status === "unverified" ? strings.t("fleet.unverified", "Could not verify ship. Check Omabit.")
              : root.ship && root.ship.status === "connect" ? strings.t("fleet.connect", "Setup → Fleet connections, then sync.")
              : root.ship && root.ship.status === "error" ? strings.t("fleet.error", "Check fleet connection and sync again.")
              : strings.t("noApps", "No apps yet. Choose Sync.")
            color: Commons.Color.menu.text
            opacity: 0.7
            font.family: Style.font.menuFamily
            font.pixelSize: Style.font.title
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
          }
        }
      }
    }
  }

  component Chip: Rectangle {
    id: chip

    property string text: ""
    property string glyph: ""
    property bool active: false
    border.width: chip.active && root.headerFocus ? 1 : 0
    border.color: Commons.Color.accent
    height: root.tabHeight
    signal clicked()

    width: Math.min(chipRow.implicitWidth + Style.spacing.controlPaddingX * 2, Style.space(194))
    radius: 0
    color: chip.active && root.manual ? root.ink
      : (chipMouse.containsMouse ? Util.alpha(Commons.Color.menu.text, 0.08) : "transparent")

    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; visible: chip.active && !root.manual; color: Commons.Color.menu.selectedText }
    Row {
      id: chipRow
      anchors.centerIn: parent
      spacing: Style.spacing.sm

      Text {
        anchors.verticalCenter: parent.verticalCenter
        visible: chip.glyph !== ""
        textFormat: Text.PlainText
        text: chip.glyph
        color: chip.active ? (root.manual ? root.paper : Commons.Color.menu.selectedText) : root.ink
        opacity: chip.active ? 1 : 0.58
        font.family: Style.font.menuFamily
        font.pixelSize: Style.font.body
      }

      Text {
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        width: Math.min(implicitWidth,Style.space(151))
        elide: Text.ElideRight
        text: chip.text
        color: chip.active ? (root.manual ? root.paper : Commons.Color.menu.selectedText) : root.ink
        opacity: chip.active ? 1 : 0.86
        font.family: Style.font.menuFamily
        font.pixelSize: Style.font.body
      }
    }

    MouseArea {
      id: chipMouse
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: chip.clicked()
    }
  }
}