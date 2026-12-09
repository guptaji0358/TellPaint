import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Generation workspace: every action goes through the Python bridge into AppController.
Item {
    id: page
    required property var snap

    readonly property var jobs: (page.snap.jobs || []).filter(function (j) { return !j.op || j.op === "image.generate" })
    readonly property var job: jobs.length > 0 ? jobs[jobs.length - 1] : null
    readonly property bool jobActive: job !== null && ["queued", "initializing", "loading_model", "ready", "generating"].indexOf(job.state) >= 0
    readonly property var backendNames: page.snap.generateBackends || []
    readonly property string previewSource: {
        if (!job || job.state !== "completed" || job.artifacts.length === 0) return ""
        return "file:///" + job.artifacts[0].replace(/\\/g, "/")
    }

    property var lastErrors: []

    ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth

        ColumnLayout {
            width: parent.width - 32
            x: 16
            y: 16
            spacing: 14

            Label { text: "Generate"; font.pixelSize: 22; font.bold: true }

            // ---- request form ---------------------------------------------------------------
            Rectangle {
                Layout.fillWidth: true
                color: "white"
                radius: 8
                border.color: "#d9dce3"
                implicitHeight: form.implicitHeight + 32

                GridLayout {
                    id: form
                    anchors.fill: parent
                    anchors.margins: 16
                    columns: 2
                    columnSpacing: 14
                    rowSpacing: 10

                    Label { text: "Prompt"; Layout.alignment: Qt.AlignTop }
                    TextArea {
                        id: promptField
                        Layout.fillWidth: true
                        Layout.preferredHeight: 90
                        placeholderText: "Describe the image to generate"
                        wrapMode: TextArea.Wrap
                    }

                    Label { text: "Backend" }
                    ComboBox {
                        id: backendBox
                        Layout.fillWidth: true
                        model: page.backendNames
                        enabled: page.backendNames.length > 0
                    }
                    Label {
                        visible: page.backendNames.length === 0
                        text: "No backend can be selected on this machine. See the Backends page."
                        color: "#8a5a00"
                        Layout.columnSpan: 2
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    Label { text: "Width / Height" }
                    RowLayout {
                        SpinBox { id: widthBox; from: 64; to: 2048; stepSize: 8; value: 512; editable: true }
                        Label { text: "×" }
                        SpinBox { id: heightBox; from: 64; to: 2048; stepSize: 8; value: 512; editable: true }
                    }

                    Label { text: "Seed" }
                    TextField {
                        id: seedField
                        Layout.fillWidth: true
                        placeholderText: "Empty = random"
                        validator: RegularExpressionValidator { regularExpression: /^[0-9]{0,10}$/ }
                    }

                    Item { Layout.fillWidth: true }
                    RowLayout {
                        spacing: 10
                        Button {
                            text: "Generate"
                            highlighted: true
                            enabled: !page.jobActive && page.backendNames.length > 0
                            onClicked: {
                                const raw = bridge.submitGeneration(promptField.text, widthBox.value, heightBox.value,
                                                                    seedField.text, backendBox.currentText)
                                const result = JSON.parse(raw)
                                page.lastErrors = result.errors || []
                            }
                        }
                        Button {
                            text: "Cancel"
                            enabled: page.jobActive && page.job && !page.job.cancel_requested
                            onClicked: bridge.cancelJob(page.job.id)
                        }
                    }
                }
            }

            // ---- validation / submission errors -----------------------------------------------
            Repeater {
                model: page.lastErrors
                delegate: Label {
                    required property string modelData
                    text: modelData
                    color: "#a01d1d"
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                }
            }

            // ---- job status and preview -------------------------------------------------------
            Rectangle {
                Layout.fillWidth: true
                color: "white"
                radius: 8
                border.color: "#d9dce3"
                implicitHeight: jobColumn.implicitHeight + 32

                ColumnLayout {
                    id: jobColumn
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 8

                    RowLayout {
                        Label { text: "Job"; font.bold: true }
                        Label {
                            text: page.job ? page.job.id + " · " + page.job.backend : "No job yet"
                            color: "#5c6373"
                        }
                        Item { Layout.fillWidth: true }
                        Label {
                            visible: page.job !== null
                            text: page.job ? (page.job.cancel_requested && page.jobActive ? "cancelling…" : page.job.state) : ""
                            font.bold: true
                            color: page.job && page.job.state === "failed" ? "#a01d1d" : "#1f2430"
                        }
                    }

                    // Progress only when the worker reports real step numbers.
                    ProgressBar {
                        Layout.fillWidth: true
                        visible: page.job !== null && page.job.step !== null && page.job.total
                        from: 0
                        to: page.job && page.job.total ? page.job.total : 1
                        value: page.job && page.job.step !== null ? page.job.step : 0
                    }
                    Label {
                        visible: page.job !== null && page.jobActive && (page.job.step === null || !page.job.total)
                        text: "Progress is not reported for this job."
                        color: "#5c6373"
                    }

                    Label {
                        visible: page.job !== null && page.job.state === "failed" && page.job.error
                        text: page.job && page.job.error ? (page.job.error.code + ": " + page.job.error.message
                              + (page.job.error.hint ? " — " + page.job.error.hint : "")) : ""
                        color: "#a01d1d"
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    Image {
                        visible: page.previewSource !== ""
                        source: page.previewSource
                        Layout.fillWidth: true
                        Layout.preferredHeight: 360
                        fillMode: Image.PreserveAspectFit
                        cache: false
                    }
                    Label {
                        visible: page.previewSource === ""
                        text: page.job && page.job.state === "completed" ? "Result saved; preview unavailable." : "No image yet."
                        color: "#5c6373"
                    }
                    Label {
                        visible: page.previewSource !== ""
                        text: page.previewSource ? page.job.artifacts[0] : ""
                        color: "#5c6373"
                        font.pixelSize: 11
                        wrapMode: Text.WrapAnywhere
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
