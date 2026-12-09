import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1100
    height: 720
    minimumWidth: 820
    minimumHeight: 540
    visible: true
    title: "TellPaint"

    // The whole controller state arrives as one JSON snapshot from the Python bridge.
    readonly property var snap: parseSnapshot(bridge.snapshotJson)
    property int page: 0

    function parseSnapshot(text) {
        try { return JSON.parse(text) } catch (e) { return { startupError: "Invalid state from backend bridge.", backends: [], jobs: [], notices: [] } }
    }

    function fmt(v) { return v === null || v === undefined ? "unknown" : (v ? "yes" : "no") }

    color: "#f4f5f7"

    // The app paints its own light surfaces, so pin a light palette; otherwise a dark OS theme makes
    // default Labels near-invisible and the input controls black on white cards.
    palette {
        window: "#f4f5f7"
        windowText: "#1f2430"
        base: "white"
        text: "#1f2430"
        placeholderText: "#7a8090"
        button: "#e6e8ee"
        buttonText: "#1f2430"
        highlight: "#3b4a6b"
        highlightedText: "white"
        dark: "#8a90a0"
        mid: "#c4c8d2"
        light: "white"
        midlight: "#eceef3"
        shadow: "#9aa0ad"
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---- navigation ---------------------------------------------------------------------
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 190
            color: "#1f2430"

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 6

                Label {
                    text: "TellPaint"
                    color: "white"
                    font.pixelSize: 20
                    font.bold: true
                    Layout.bottomMargin: 14
                }

                Repeater {
                    model: ["Edit", "Generate", "Backends", "Resources"]
                    delegate: Button {
                        required property int index
                        required property string modelData
                        Layout.fillWidth: true
                        text: modelData
                        highlighted: win.page === index
                        flat: true
                        onClicked: win.page = index
                        contentItem: Text {
                            text: parent.text
                            color: "white"
                            font.pixelSize: 14
                            verticalAlignment: Text.AlignVCenter
                            leftPadding: 8
                        }
                        background: Rectangle {
                            radius: 6
                            color: parent.highlighted ? "#3b4a6b" : (parent.hovered ? "#2a3247" : "transparent")
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                Label {
                    text: win.snap.workerAlive ? "Worker: running" : "Worker: stopped"
                    color: win.snap.workerAlive ? "#8fd694" : "#f2a6a6"
                    font.pixelSize: 12
                }
            }
        }

        // ---- main column --------------------------------------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Rectangle {
                visible: (win.snap.startupError || "") !== ""
                Layout.fillWidth: true
                Layout.preferredHeight: visible ? implicitHeight : 0
                color: "#fbe3e3"
                implicitHeight: startupLabel.implicitHeight + 16
                Label {
                    id: startupLabel
                    anchors.fill: parent
                    anchors.margins: 8
                    wrapMode: Text.WordWrap
                    color: "#7a1d1d"
                    text: "Startup problem: " + (win.snap.startupError || "")
                }
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: win.page

                EditorPage {
                }
                GeneratePage {
                    snap: win.snap
                }
                BackendsPage {
                    snap: win.snap
                }
                ResourcesPage {
                    snap: win.snap
                }
            }
        }
    }

    onClosing: bridge.shutdown()
}
