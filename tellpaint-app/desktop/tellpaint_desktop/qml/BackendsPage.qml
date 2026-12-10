import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Backend status from the registry/capabilities reply. Refresh never loads model weights.
Item {
    id: page
    required property var snap

    ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth

        ColumnLayout {
            width: parent.width - 32
            x: 16
            y: 16
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                Label { text: "Backends"; font.pixelSize: 22; font.bold: true }
                Item { Layout.fillWidth: true }
                Button { text: "Refresh"; onClicked: bridge.refreshBackends() }
            }

            Label {
                visible: (page.snap.backends || []).length === 0
                text: "No backend information yet. Press Refresh."
                color: "#5c6373"
            }

            Repeater {
                model: page.snap.backends || []
                delegate: Rectangle {
                    required property var modelData
                    readonly property var b: modelData
                    Layout.fillWidth: true
                    color: "white"
                    radius: 8
                    border.color: "#d9dce3"
                    implicitHeight: col.implicitHeight + 28

                    ColumnLayout {
                        id: col
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Label { text: b.name; font.bold: true; font.pixelSize: 16 }
                            Label {
                                text: b.kind + " · " + (b.license || "license unknown")
                                color: "#5c6373"
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignTop
                                wrapMode: Text.WordWrap
                            }
                            Label {
                                text: b.selectable ? "Selectable" : "Not selectable"
                                font.bold: true
                                color: b.selectable ? "#1d7a33" : "#8a5a00"
                            }
                            Label {
                                text: page.statusText(b.status)
                                font.bold: true
                                color: b.status === "ready" ? "#1d7a33" : "#8a5a00"
                            }
                        }
                        GridLayout {
                            columns: 2
                            columnSpacing: 18
                            Label { text: "Installed (dependencies)"; color: "#5c6373" }
                            Label { text: fmtV(b.installed) }
                            Label { text: "Model weights"; color: "#5c6373" }
                            Label { text: fmtV(b.weights) }
                            Label { text: "Hardware compatible"; color: "#5c6373" }
                            Label { text: fmtV(b.hardware) }
                            Label { text: "Initialized"; color: "#5c6373" }
                            Label { text: fmtV(b.initialized) }
                            Label { text: "Validated"; color: "#5c6373" }
                            Label { text: fmtV(b.validated) }
                            Label { text: "Available"; color: "#5c6373" }
                            Label { text: fmtV(b.available) }
                        }
                        Label {
                            visible: (b.block_reason || "") !== "" || (b.reason || "") !== ""
                            text: "Reason: " + (b.block_reason || b.reason)
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                            color: "#5c6373"
                        }
                    }
                }
            }
        }
    }

    function statusText(st) {
        return ({ ready: "Ready", not_installed: "Not installed", dependencies_missing: "Dependencies missing",
                  weights_missing: "Weights missing", hardware_unavailable: "Hardware unavailable",
                  insufficient_resources: "Insufficient resources", not_validated: "Not validated on real hardware",
                  restricted: "Restricted" })[st] || (st || "")
    }
    function fmtV(v) { return v === null || v === undefined ? "unknown" : (v ? "yes" : "no") }
}
