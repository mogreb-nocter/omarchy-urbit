import QtQuick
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

  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/urbit-layer"
  readonly property string script: decodeURIComponent(String(Qt.resolvedUrl("urbit_layer.py")).replace(/^file:\/\//, ""))
  readonly property var ship: shipIndex < ships.length ? ships[shipIndex] : null

  // Sizes follow AppGrid so the two read as one family.
  readonly property int iconSize: Math.round(56 * Style.fontScale)
  readonly property int labelHeight: Math.ceil(labelMetrics.height) * 2
  readonly property int cellGutter: Style.spacing.sm
  readonly property int cellPadding: Style.spacing.lg
  readonly property int cellWidth: Math.round(iconSize * 2.2)
  readonly property int cellHeight: cellPadding * 2 + iconSize + Style.spacing.md + labelHeight
  readonly property int maxColumns: 5
  property bool headerFocus: false
  readonly property int countHere: ship ? ship.apps.length : 3
  readonly property int stride: Math.max(1, Math.ceil(countHere / Math.max(1, Math.ceil(countHere / columns))))
  readonly property int pitch: Math.floor(gridWidth / stride)
  readonly property int mostApps: {
    var most = 0
    for (var i = 0; i < ships.length; i++) most = Math.max(most, (ships[i].apps || []).length)
    return most
  }
  // The card keeps one height across ships, so switching tabs never jumps.
  readonly property int rows: Math.max(2, Math.min(4, Math.ceil(mostApps / columns)))
  readonly property int borderWidth: Math.max(1, Style.space(2))
  readonly property int contentMargin: Style.spacing.panelPadding
  readonly property int inset: contentMargin + borderWidth
  readonly property int headerHeight: Math.max(Style.space(36), Style.font.heading + Style.spacing.controlPaddingY * 2)
  readonly property int tabHeight: Math.max(Style.space(30), Style.font.body + Style.spacing.controlPaddingY * 2)
  readonly property int sectionSpacing: Style.spacing.xl
  readonly property int screenMargin: Style.space(40)
  readonly property int cardWidth: Math.min(panel.width - screenMargin * 2, maxColumns * cellWidth + inset * 2)
  readonly property int columns: Math.max(1, Math.floor((cardWidth - inset * 2) / cellWidth))
  readonly property int gridWidth: columns * cellWidth
  readonly property int cardHeight: Math.min(panel.height - screenMargin * 2,
    inset * 2 + headerHeight + tabHeight + sectionSpacing * 2 + rows * cellHeight)

  function open(payloadJson) {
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
    root.ships = data && Array.isArray(data.ships) ? data.ships : []
    root.loaded = true
    root.syncing = false
    root.rebuild()
  }

  function rebuild() {
    pointerGate.reset()
    var list = root.ship && Array.isArray(root.ship.apps) ? root.ship.apps : [
      {desk:"connect", title:"Connect via Omabit", glyph:"\u{F033E}"},
      {desk:"sync", title:root.syncing ? "Syncing…" : "Sync apps", glyph:"\u{F04E6}"},
      {desk:"doctor", title:"Check", glyph:"\u{F04D9}"}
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
    var app = root.apps[index]
    if (!app) return
    if (!root.ship) {
      if (app.desk === "connect") {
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

  FontMetrics {
    id: labelMetrics
    font.family: Style.font.menuFamily
    font.pixelSize: Style.font.body
  }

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
      radius: Style.cornerRadius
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

      Column {
        width: root.gridWidth
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: card.contentTopInset
        anchors.bottomMargin: card.contentBottomInset
        spacing: root.sectionSpacing

        // Search line, as in Omarchy's app grid.
        Rectangle {
          x: root.cellGutter
          width: parent.width - root.cellGutter * 2
          height: root.headerHeight
          radius: Style.cornerRadius
          color: Util.alpha(Commons.Color.menu.text, 0.06)

          Text {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: Style.spacing.controlPaddingX
            anchors.rightMargin: Style.spacing.controlPaddingX
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: root.filterText || strings.t("search", "Search %1…").arg(root.ship ? root.ship.label : "Setup")
            color: Commons.Color.menu.text
            opacity: root.filterText ? 1 : 0.58
            font.family: Style.font.menuFamily
            font.pixelSize: Style.font.heading
            elide: Text.ElideRight
          }
        }

        // Ships on the left (Tab switches), setup on the right.
        Item {
          x: root.cellGutter
          width: parent.width - root.cellGutter * 2
          height: root.tabHeight

          Row {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: Style.spacing.sm

            Repeater {
              model: root.ships
              delegate: Chip {
                required property var modelData
                required property int index
                height: root.tabHeight
                glyph: String(index + 1)
                text: String(modelData.label || modelData.ship)
                active: index === root.shipIndex
                onClicked: { root.headerFocus = false; root.setShip(index) }
              }
            }
          }

          Row {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: Style.spacing.sm

            Text {
              anchors.verticalCenter: parent.verticalCenter
              text: "Lab (WIP)"
              font.family: Style.font.menuFamily
              font.pixelSize: Style.font.body
              color: Commons.Color.menu.text
              opacity: 0.46
              visible: root.gridWidth >= Style.space(560)
            }
            Chip {
              height: root.tabHeight
              active: root.shipIndex === root.ships.length
              glyph: "\u{F0493}"
              text: "Setup"
              onClicked: { root.headerFocus = false; root.setShip(root.ships.length) }
            }
          }
        }

        Item {
          width: parent.width
          height: parent.height - root.headerHeight - root.tabHeight - root.sectionSpacing * 2

          GridView {
            id: grid
            objectName: "urbitAppGrid"
            anchors.fill: parent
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

              width: root.pitch
              height: root.cellHeight

              Rectangle {
                id: tile
                anchors.horizontalCenter: parent.horizontalCenter
                y: root.cellPadding
                width: root.iconSize
                height: width
                radius: Math.max(Style.cornerRadius, width * 0.23)
                color: Util.alpha(symbol.color, cell.selected ? 0.22 : 0.10)
                Text {
                  id: symbol
                  anchors.centerIn: parent
                  textFormat: Text.PlainText
                  text: cell.modelData.glyph
                  color: cell.selected ? Commons.Color.accent : Commons.Color.menu.text
                  font.family: Style.font.menuFamily
                  font.pixelSize: Math.round(root.iconSize * 0.62)
                }
              }

              // The selection marks the app's name, not the whole cell (as AppGrid does).
              Rectangle {
                anchors.centerIn: label
                width: Math.min(cell.width - root.cellGutter * 2, label.contentWidth + Style.spacing.md * 2)
                height: label.contentHeight + Style.spacing.xs * 2
                radius: Style.cornerRadius
                color: cell.selected ? Commons.Color.menu.selectedBackground : "transparent"
              }

              Text {
                id: label
                anchors.top: tile.bottom
                anchors.topMargin: Style.spacing.md
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width - (root.cellGutter + Style.spacing.md) * 2
                textFormat: Text.PlainText
                text: String(cell.modelData.title || cell.modelData.desk)
                color: cell.selected ? Commons.Color.menu.selectedText : Commons.Color.menu.text
                font.family: Style.font.menuFamily
                font.pixelSize: Style.font.body
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignTop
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
                onClicked: root.launch(cell.index)
              }
            }
          }

          Text {
            anchors.centerIn: parent
            width: parent.width - root.contentMargin * 2
            visible: root.loaded && root.apps.length === 0
            textFormat: Text.PlainText
            text: root.filterText
              ? strings.t("noMatch", "No apps match “%1”").arg(root.filterText)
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

  // A ship tab or a quiet setup action. Inline components cannot see ids
  // outside themselves, so sizes come in as properties or from Style.
  component Chip: Rectangle {
    id: chip

    property string text: ""
    property string glyph: ""
    property bool active: false
    border.width: chip.active && root.headerFocus ? 1 : 0
    border.color: Commons.Color.accent
    property bool quiet: false
    signal clicked()

    width: chipRow.implicitWidth + Style.spacing.controlPaddingX * 2
    radius: Style.cornerRadius
    color: chip.active ? Commons.Color.menu.selectedBackground
      : (chipMouse.containsMouse ? Util.alpha(Commons.Color.menu.text, 0.08) : "transparent")

    Row {
      id: chipRow
      anchors.centerIn: parent
      spacing: Style.spacing.sm

      Text {
        anchors.verticalCenter: parent.verticalCenter
        visible: chip.glyph !== ""
        textFormat: Text.PlainText
        text: chip.glyph
        color: chip.active ? Commons.Color.menu.selectedText : Commons.Color.menu.text
        opacity: chip.active ? 1 : 0.58
        font.family: Style.font.menuFamily
        font.pixelSize: Style.font.body
      }

      Text {
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: chip.text
        color: chip.active ? Commons.Color.menu.selectedText : Commons.Color.menu.text
        opacity: chip.active ? 1 : (chip.quiet ? 0.58 : 0.8)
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