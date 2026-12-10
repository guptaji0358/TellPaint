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

            // Worker failure: failed to start, exited unexpectedly or unresponsive. Shows exit code and recent stderr.
            Rectangle {
                id: workerBanner
                readonly property var w: win.snap.worker || null
                readonly property bool bad: w !== null && ["failed_to_start", "exited", "unresponsive"].indexOf(w.state) >= 0
                visible: bad
                Layout.fillWidth: true
                Layout.preferredHeight: visible ? bannerCol.implicitHeight + 16 : 0
                color: "#fbe3e3"
                ColumnLayout {
                    id: bannerCol
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 4
                    Label {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        color: "#7a1d1d"
                        font.bold: true
                        text: workerBanner.bad ? workerBanner.w.message : ""
                    }
                    Button {
                        id: detailsBtn
                        text: checked ? "Hide details" : "Show details"
                        checkable: true
                        visible: workerBanner.bad && (workerBanner.w.stderr_tail || []).length > 0
                    }
                    TextArea {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 120
                        visible: detailsBtn.checked
                        readOnly: true
                        selectByMouse: true
                        font.family: "Consolas"
                        font.pixelSize: 12
                        wrapMode: TextArea.Wrap
                        text: workerBanner.bad ? (workerBanner.w.stderr_tail || []).join("
") : ""
                    }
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

    // Closing never blocks the UI: the first close request starts a bounded, non-blocking shutdown and is ignored;
    // the app exits when the bridge reports the worker is gone (bridge.quitRequested).
    onClosing: function(close) {
        if (bridge.shutdownDone) return
        close.accepted = false
        bridge.requestShutdown()
    }

    // ---- shutdown overlay -----------------------------------------------------------------------
    Rectangle {
        id: shutdownOverlay
        readonly property var sd: win.snap.shutdown || null
        visible: sd !== null
        anchors.fill: parent
        z: 100
        color: "#cc1f2430"
        MouseArea { anchors.fill: parent; hoverEnabled: true }  // swallow input while closing
        ColumnLayout {
            anchors.centerIn: parent
            width: Math.min(parent.width - 64, 520)
            spacing: 10
            BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: shutdownOverlay.sd !== null && !shutdownOverlay.sd.done }
            Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                color: "white"
                font.pixelSize: 16
                text: {
                    const d = shutdownOverlay.sd
                    if (!d) return ""
                    if (d.error) return "Shutdown problem: " + d.error
                    if (d.done) return d.forced ? "Worker was force-terminated. Closing." : "Worker stopped. Closing."
                    return ({ cancelling: "Cancelling active jobs…", stopping: "Stopping the worker…",
                              terminating: "Worker did not stop in time; terminating it…" })[d.phase] || "Shutting down…"
                }
            }
            Button {
                Layout.alignment: Qt.AlignHCenter
                visible: shutdownOverlay.sd !== null && shutdownOverlay.sd.done && shutdownOverlay.sd.error !== ""
                text: "Quit anyway"
                onClicked: bridge.quitAnyway()
            }
        }
    }
}
