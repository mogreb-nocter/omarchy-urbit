import QtQuick
import QtTest
import Quickshell
import Quickshell.Io

// Loads the real launcher the way Omarchy does, and unloads it when it closes.
// Steps come from test_launcher.py; keys and clicks go through the window.
ShellRoot {
  id: shell
  property bool open: true
  property var steps: JSON.parse(Quickshell.env("STEPS"))
  property int at: 0
  property real since: Date.now()
  readonly property var app: loader.item
  readonly property var host: ({hide: () => { shell.open = false }})

  function find(item, name) {
    if (!item) return null
    if (item.objectName === name) return item
    for (const child of item.children || []) {
      const found = find(child, name)
      if (found) return found
    }
    return null
  }
  function grid() {
    for (const child of app.data) {
      const found = child.contentItem ? find(child.contentItem, "urbitAppGrid") : null
      if (found) return found
    }
    return null
  }
  function view() {
    if (!app) return {open: false}
    const chosen = app.apps[app.selectedIndex]
    return {open: true, bench: app.bench, caption: app.labMessage, header: app.headerFocus, filter: app.filterText,
            chosen: chosen ? chosen.title : "", tools: app.apps.map(a => (a.off ? "-" : "") + a.title)}
  }
  // True when the step is done. "wait" steps are asked again until they are.
  function step(kind, value) {
    if (kind === "wait") return !!app && app.labMessage.includes(value)
    if (kind === "tool") return !!app && app.apps.some(a => a.title === value && !a.off)
    if (kind === "gone") return !app
    if (kind === "sleep") return Date.now() - since >= value
    if (kind === "key") events.keyClick(Qt["Key_" + value], Qt.NoModifier, -1)
    else if (kind === "type") for (const c of value) events.keyClickChar(c, Qt.NoModifier, -1)
    else if (kind === "click") {
      const cell = grid().itemAtIndex(app.apps.findIndex(a => a.title === value))
      events.mouseClick(cell, cell.width / 2, cell.height / 2, Qt.LeftButton, Qt.NoModifier, -1)
    } else if (kind === "lab") {
      if (!app || !app.loaded) return false
      app.setShip(app.ships.length)
    }
    else if (kind === "unload") open = false
    else if (kind === "reopen") open = true
    return true
  }

  TestEvent { id: events }
  // A test can ask for an unload at an exact moment by creating this file.
  Timer {
    interval: 20; repeat: true; running: Quickshell.env("BEFORE_SHELL") !== null
    onTriggered: flag.reload()
  }
  FileView {
    id: flag
    path: "/tmp/fake/close"
    printErrors: false
    property bool used: false
    onLoaded: if (!used) { used = true; shell.open = false }
  }
  Loader {
    id: loader
    active: shell.open
    source: Qt.resolvedUrl("plug/UrbitApps.qml")
    onLoaded: {
      item.shell = shell.host
      item.manifest = {id: "berman.urbit"}
      item.open("{}")
    }
  }
  Timer {
    interval: 40
    repeat: true
    running: true
    onTriggered: {
      const [kind, value] = shell.steps[shell.at]
      let done = false, late = Date.now() - shell.since > 25000
      try { done = shell.step(kind, value) } catch (e) { console.log("STEP " + JSON.stringify({error: String(e), kind: kind, value: value})); late = true }
      if (!done && !late) return
      console.log("STEP " + JSON.stringify({kind: kind, value: value, late: late && !done, view: shell.view()}))
      shell.at++
      shell.since = Date.now()
      if (late && !done || shell.at === shell.steps.length) Qt.quit()
    }
  }
}
