import QtQuick
import Quickshell

// Stands in for Omarchy's overlay, which needs a compositor. Everything inside it is real.
FloatingWindow {
  property bool shown: false
  visible: shown
  implicitWidth: 1000
  implicitHeight: 800
}
