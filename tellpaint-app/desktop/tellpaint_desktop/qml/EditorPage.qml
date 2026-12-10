import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Image editing workspace. All state lives in Python (`editor`); this file only draws and forwards intents.
Item {
    id: page
    readonly property var st: parse(editor.editorJson)
    readonly property var img: st.image
    readonly property var job: st.job
    property string op: "image.inpaint"
    property bool panTool: false
    property string localMsg: ""

    function parse(t) { try { return JSON.parse(t) } catch (e) { return { ops: {}, error: "Invalid editor state." } } }
    function fileUrl(p) { return p ? "file:///" + p.replace(/\\/g, "/") : "" }
    function paramsJson() {
        if (op === "image.upscale") return JSON.stringify({ factor: factorBox.value / 10 })
        if (op === "image.denoise") return JSON.stringify({ strength: strengthBox.value })
        if (op === "image.adjust") return JSON.stringify({ exposure: expBox.value / 100, contrast: conBox.value / 100,
                                                            saturation: satBox.value / 100, warmth: warmBox.value / 100 })
        if (op === "image.outpaint") return JSON.stringify({ top: padBox.value, bottom: padBox.value, left: padBox.value, right: padBox.value })
        if (op === "image.edit") {
            const p = { prompt: promptField.text }
            if (seedField.text.trim() !== "") p.seed = Number(seedField.text)
            return JSON.stringify(p)
        }
        return JSON.stringify({ radius: 3 })
    }
    function run() {
        const r = JSON.parse(editor.runEdit(op, paramsJson()))
        localMsg = (r.errors || []).join(" ")
    }

    FileDialog {
        id: openDialog
        title: "Open image"
        nameFilters: ["Images (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff)", "All files (*)"]
        onAccepted: editor.openImage(selectedFile.toString())
    }
    FileDialog {
        id: exportDialog
        title: "Export result"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "png"
        nameFilters: ["PNG (*.png)", "JPEG (*.jpg *.jpeg)", "WebP (*.webp)", "BMP (*.bmp)"]
        onAccepted: editor.exportResult(selectedFile.toString())
    }
    FileDialog {
        id: maskDialog
        title: "Save mask"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "png"
        nameFilters: ["PNG (*.png)"]
        onAccepted: editor.saveMask(selectedFile.toString())
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        // ---- top bar -------------------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label { text: "Edit"; font.pixelSize: 22; font.bold: true }
            Button { text: "Open image…"; onClicked: openDialog.open() }
            Button { text: "Fit"; enabled: page.img !== null && page.img !== undefined; onClicked: editor.fitToWindow() }
            Button { text: "100%"; enabled: page.img !== null && page.img !== undefined; onClicked: editor.actualSize() }
            Button { text: "−"; enabled: page.img !== null && page.img !== undefined; onClicked: editor.zoomCentered(1 / 1.25) }
            Button { text: "+"; enabled: page.img !== null && page.img !== undefined; onClicked: editor.zoomCentered(1.25) }
            Label { text: page.img ? Math.round(page.st.zoom * 100) + "%" : ""; color: "#5c6373" }
            Label {
                visible: !!page.img
                Layout.fillWidth: true
                elide: Text.ElideMiddle
                horizontalAlignment: Text.AlignRight
                color: "#5c6373"
                text: page.img ? page.img.name + " · " + page.img.width + "×" + page.img.height + " · " + page.img.format
                                 + " " + page.img.mode + " · " + Math.round(page.img.bytes / 1024) + " KiB" : ""
            }
        }

        Label {
            visible: (page.st.error || "") !== "" || page.localMsg !== ""
            text: (page.st.error || "") + " " + page.localMsg
            color: "#a01d1d"; wrapMode: Text.WordWrap; Layout.fillWidth: true
        }
        Label { visible: (page.st.message || "") !== ""; text: page.st.message || ""; color: "#1d6a2e" }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10

            // ---- tool panel -------------------------------------------------------------------
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: 230
                color: "white"; radius: 8; border.color: "#d9dce3"
                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 10
                    contentWidth: availableWidth
                    ColumnLayout {
                        width: parent.width
                        spacing: 8
                        Label { text: "Mask brush"; font.bold: true }
                        RowLayout {
                            Button { text: "Paint"; checkable: true; checked: !page.st.erase && !page.panTool
                                     onClicked: { page.panTool = false; editor.setEraser(false) } }
                            Button { text: "Erase"; checkable: true; checked: !!page.st.erase && !page.panTool
                                     onClicked: { page.panTool = false; editor.setEraser(true) } }
                            Button { text: "Pan"; checkable: true; checked: page.panTool; onClicked: page.panTool = !page.panTool }
                        }
                        Label { text: "Size: " + (page.st.brush || 0) + " px (image pixels)" }
                        Slider { Layout.fillWidth: true; from: 1; to: 300; value: page.st.brush || 40
                                 onMoved: editor.setBrushSize(Math.round(value)) }
                        CheckBox { text: "Show mask"; checked: page.st.maskVisible !== false
                                   onToggled: editor.setMaskVisible(checked) }
                        RowLayout {
                            Button { text: "Undo"; enabled: !!page.st.canUndo && !(page.job && page.job.active); onClicked: editor.undo() }
                            Button { text: "Redo"; enabled: !!page.st.canRedo && !(page.job && page.job.active); onClicked: editor.redo() }
                        }
                        RowLayout {
                            Button { text: "Clear"; enabled: !page.st.maskEmpty; onClicked: editor.clearMask() }
                            Button { text: "Reset"; enabled: !!page.img; onClicked: editor.resetMask() }
                        }
                        Label { text: "Mask covers " + (page.st.coverage || 0) + "% of the image"; color: "#5c6373"; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        Button { text: "Save mask…"; enabled: !!page.img; onClicked: maskDialog.open() }

                        Rectangle { Layout.fillWidth: true; height: 1; color: "#d9dce3" }
                        Label { text: "Operation"; font.bold: true }
                        ComboBox {
                            id: opBox
                            Layout.fillWidth: true
                            textRole: "text"; valueRole: "value"
                            model: Object.keys(page.st.ops || {}).map(function (k) { return { value: k, text: page.st.ops[k] } })
                            onActivated: page.op = currentValue
                            Component.onCompleted: currentIndex = indexOfValue(page.op)
                        }
                        Label { visible: page.op === "image.inpaint"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: "#5c6373"
                                text: "Classical fill from surrounding pixels. Not generative: it cannot invent new content. Pixels outside the mask stay identical." }
                        RowLayout { visible: page.op === "image.upscale"; Label { text: "Factor ×" }
                            SpinBox { id: factorBox; from: 11; to: 40; value: 20; stepSize: 5
                                      textFromValue: function (v) { return (v / 10).toFixed(1) } } }
                        RowLayout { visible: page.op === "image.denoise"; Label { text: "Strength" }
                            SpinBox { id: strengthBox; from: 1; to: 30; value: 5 } }
                        ColumnLayout {
                            visible: page.op === "image.edit"; Layout.fillWidth: true
                            Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: "#5c6373"
                                    text: "Generative AI edit. Uses the FLUX.2 klein backend, which is NOT validated on real hardware: it runs only once that backend is validated. The mask is not used." }
                            Label { text: "Prompt" }
                            TextField { id: promptField; Layout.fillWidth: true; placeholderText: "Describe the edit" }
                            RowLayout { Label { text: "Seed (optional)" }
                                        TextField { id: seedField; Layout.fillWidth: true; placeholderText: "random"; inputMethodHints: Qt.ImhDigitsOnly } }
                        }
                        RowLayout { visible: page.op === "image.outpaint"; Label { text: "Pad px" }
                            SpinBox { id: padBox; from: 1; to: 512; value: 32 } }
                        GridLayout {
                            visible: page.op === "image.adjust"; columns: 2
                            Label { text: "Exposure %" } SpinBox { id: expBox; from: 10; to: 300; value: 100 }
                            Label { text: "Contrast %" } SpinBox { id: conBox; from: 10; to: 300; value: 100 }
                            Label { text: "Saturation %" } SpinBox { id: satBox; from: 0; to: 300; value: 100 }
                            Label { text: "Warmth %" } SpinBox { id: warmBox; from: -100; to: 100; value: 0 }
                        }
                        RowLayout {
                            Button {
                                text: "Apply"; highlighted: true
                                enabled: !!page.img && !(page.job && page.job.active) && !!page.st.workerAlive
                                onClicked: page.run()
                            }
                            Button {
                                text: "Cancel"
                                enabled: !!page.job && page.job.active && !page.job.cancel_requested
                                onClicked: editor.cancelEdit()
                            }
                        }
                        Label {
                            visible: !!page.job
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            text: page.job ? (page.job.op + " · " + (page.job.cancel_requested && page.job.active ? "cancelling…" : page.job.state)
                                  + (page.job.error ? "\n" + page.job.error.code + ": " + page.job.error.message : "")) : ""
                            color: page.job && page.job.state === "failed" ? "#a01d1d" : "#1f2430"
                        }
                        BusyIndicator { running: !!page.job && page.job.active; visible: running }
                    }
                }
            }

            // ---- canvas ----------------------------------------------------------------------
            Rectangle {
                id: viewport
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 200
                implicitWidth: 200
                color: "#2b2f3a"; radius: 8; clip: true
                onWidthChanged: editor.setViewSize(width, height)
                onHeightChanged: editor.setViewSize(width, height)
                Component.onCompleted: editor.setViewSize(width, height)

                Image {
                    id: baseImage
                    visible: !!page.img
                    source: page.img ? page.fileUrl(page.img.path) : ""
                    x: page.st.panX || 0; y: page.st.panY || 0
                    width: page.img ? page.img.width * page.st.zoom : 0
                    height: page.img ? page.img.height * page.st.zoom : 0
                    smooth: page.st.zoom < 1; mipmap: true; cache: false; asynchronous: true
                    onStatusChanged: if (status === Image.Error) page.localMsg = "The image could not be displayed."
                }
                Image {
                    visible: !!page.img && page.st.maskVisible !== false
                    source: page.img ? "image://mask/" + page.st.maskVersion : ""
                    x: baseImage.x; y: baseImage.y; width: baseImage.width; height: baseImage.height
                    smooth: false; cache: false
                }
                // brush cursor ring
                Rectangle {
                    id: ring
                    visible: area.containsMouse && !!page.img && !page.panTool
                    width: (page.st.brush || 1) * (page.st.zoom || 1); height: width; radius: width / 2
                    x: area.mouseX - width / 2; y: area.mouseY - height / 2
                    color: "transparent"; border.color: page.st.erase ? "#4aa3ff" : "#ff5070"; border.width: 1
                }

                MouseArea {
                    id: area
                    anchors.fill: parent
                    enabled: !!page.img
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                    property bool painting: false
                    property bool panning: false
                    property real lx: 0
                    property real ly: 0
                    cursorShape: page.panTool || panning ? Qt.OpenHandCursor : Qt.CrossCursor
                    onPressed: function (m) {
                        lx = m.x; ly = m.y
                        if (m.button === Qt.MiddleButton || page.panTool) { panning = true }
                        else { painting = true; editor.beginStroke(m.x, m.y) }
                    }
                    onPositionChanged: function (m) {
                        if (panning) { editor.panBy(m.x - lx, m.y - ly); lx = m.x; ly = m.y }
                        else if (painting) editor.strokeTo(m.x, m.y)
                    }
                    onReleased: { if (painting) editor.endStroke(); painting = false; panning = false }
                    onCanceled: { if (painting) editor.endStroke(); painting = false; panning = false }
                    onWheel: function (w) { editor.zoomAt(w.x, w.y, w.angleDelta.y > 0 ? 1.15 : 1 / 1.15) }
                }

                // empty / loading states
                Column {
                    anchors.centerIn: parent
                    visible: !page.img
                    spacing: 10
                    BusyIndicator { running: !!page.st.loading; visible: running; anchors.horizontalCenter: parent.horizontalCenter }
                    Label {
                        text: page.st.loading ? "Loading image…" : "No image open.\nUse “Open image…” to start editing."
                        color: "#c4c8d2"; horizontalAlignment: Text.AlignHCenter
                    }
                }
            }

            // ---- result ----------------------------------------------------------------------
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: 260
                color: "white"; radius: 8; border.color: "#d9dce3"
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 10; spacing: 8
                    Label { text: "Result"; font.bold: true }
                    Image {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        visible: !!page.st.result
                        source: page.st.result ? page.fileUrl(page.st.result) : ""
                        fillMode: Image.PreserveAspectFit; cache: false; asynchronous: true
                    }
                    Label { visible: !page.st.result; text: "No result yet."; color: "#5c6373" }
                    Label { visible: !!page.st.result; text: page.st.result || ""; font.pixelSize: 10; color: "#5c6373"
                            wrapMode: Text.WrapAnywhere; Layout.fillWidth: true }
                    Button { text: "Export…"; enabled: !!page.st.result; onClicked: exportDialog.open() }
                    Button { text: "Edit this result"; enabled: !!page.st.result; onClicked: editor.useResultAsInput() }
                }
            }
        }
    }
}
