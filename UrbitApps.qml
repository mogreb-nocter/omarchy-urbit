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
  readonly property string plate: !ship ? "plate-2" : identity === "wire" ? "plate-1" : "plate-0"
  readonly property color ink: Commons.Color.menu.text
  readonly property color paper: Commons.Color.menu.background
  readonly property color rule: Util.alpha(ink, 0.24)
  readonly property var bitmaps: ["groups","glurff","grubbery","hawk","hawk-s3","noltbook","pals","webterm","trunk","planet-picker","connect","sync","doctor","appearance"]
  readonly property int maxColumns: 5
  property bool headerFocus: false
  readonly property int cellGutter: Style.spacing.sm
  readonly property int iconSize: Style.space(manual ? 24 : 32)
  readonly property int cellHeight: Style.space(choosing ? 60 : manual ? 52 : nativeView ? 104 : 84)
  readonly property int countHere: ship ? ship.apps.length : choosing ? 3 : 3 + Number(fleetEnabled) + Number(desktopEnabled)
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
    root.choosing = false
    root.filterText = ""
    root.selectedIndex = 0
    root.headerFocus = false
    root.shipIndex = 0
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
    const setup = root.loaded && !root.ship && root.opened
    root.fleetEnabled = !!data && data.fleet === true
    root.desktopEnabled = !data || data.desktop !== false
    root.ships = data && Array.isArray(data.ships) ? data.ships : []
    const index = root.ships.findIndex(s => s.profile === current)
    // Never transfer a pending Enter to another identity on partial sync.
    if (root.opened && current && index < 0) {
      root.headerFocus = true
      root.setShip(root.ships.length) // neutral Setup tab, not another ship
    } else {
      root.shipIndex = setup ? root.ships.length : Math.max(0, index)
    }
    root.loaded = true
    root.syncing = false
    root.rebuild()
  }

  function rebuild() {
    pointerGate.reset()
    Qt.callLater(function() {
      if (root.ship) shipTabs.positionViewAtIndex(root.shipIndex, ListView.Contain)
    })
    var list = root.ship && Array.isArray(root.ship.apps) ? root.ship.apps : [
      {desk:"connect", title:"Connect via Omabit", glyph:"\u{F033E}"},
      {desk:"sync", title:root.syncing ? "Syncing…" : "Sync apps", glyph:"\u{F04E6}"},
      {desk:"doctor", title:"Diagnostics"},
      {desk:"appearance", title:"Appearance"}
    ]
    if (!root.ship && !root.desktopEnabled) list.shift()
    if (!root.ship && root.fleetEnabled)
      list.push({desk:"fleet", title:strings.t("fleet.connections", "Fleet connections")})
    if (root.choosing) list = [
      {desk:"native", title:"Native"},
      {desk:"illustrated", title:"Illustrated"},
      {desk:"manual", title:"Field Manual"}
    ]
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
    var count = root.ships.length + 1
    root.shipIndex = (index + count) % count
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
    if (!root.ship) {
      if (root.choosing) {
        if (!root.styles.includes(app.desk)) return
        root.layout = app.desk
        root.saveError = false
        preference.setText(app.desk + "\n")
        root.setShip(0)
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
    Quickshell.execDetached(["/usr/bin/env", "python3", root.script, "open", profile, String(app.desk)])
    root.dismiss()
  }

  function run(command) {
    if (command === "sync") { root.syncing = true; root.rebuild() }
    Quickshell.execDetached(["/usr/bin/env", "python3", root.script, command, "--notify"])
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
            Text {
              anchors.verticalCenter: parent.verticalCenter
              text: "Lab (WIP)"
              font.family: Style.font.menuFamily
              font.pixelSize: Style.font.body
              color: root.ink
              opacity: 0.46
              visible: root.gridWidth >= Style.space(560) && root.ships.length <= 2
            }
            Chip {
              active: !root.ship
              text: "Setup"
              onClicked: { root.headerFocus = false; root.setShip(root.ships.length) }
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
                text: root.ship ? "FIG. " + String(root.shipIndex+1).padStart(2,"0") + "  /  PLANET" : "FIG. 03  /  SETUP"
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
              text: root.saveError ? "Could not save appearance" : root.filterText || (root.ship && root.ship.status ? root.ship.label : root.choosing ? "Appearance" : "\u{F0349}  Search " + (root.ship ? "apps" : "setup"))
              elide: Text.ElideRight
            }
            Text {
              anchors.right: parent.right; anchors.rightMargin: Style.space(10)
              anchors.verticalCenter: parent.verticalCenter
              text: root.filterText ? "Esc clear" : root.choosing ? "Esc back" : "Tab ⇥"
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
                x: cell.horizontal ? Style.space(14) : Math.floor((cell.width-width)/2)
                y: cell.horizontal ? Math.floor((cell.height-height)/2) : Math.floor((cell.height-height-Style.space(26))/2)
                width: root.iconSize; height: width
                color: cell.tint
                smooth: false
                source: Qt.resolvedUrl("art/"+(root.bitmaps.includes(cell.modelData.desk) ? cell.modelData.desk : "other")+"-32.png")
              }
              Text {
                x: !cell.horizontal ? 3 : root.choosing ? Style.space(18) : icon.x + icon.width + Style.space(12)
                y: cell.horizontal ? 0 : icon.y + icon.height + Style.space(6)
                width: cell.width-x-4
                height: cell.height-y
                textFormat: Text.PlainText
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
              ? strings.t("noMatch", "No apps match “%1”").arg(root.filterText)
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
