import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Resource diagnostics. Values the worker could not measure are shown as "not measured".
Item {
    id: page
    required property var snap

    readonly property var res: page.snap.resources
    function show(v, unit) {
        return v === null || v === undefined ? "not measured" : (v + (unit || ""))
    }
    function yesNo(v) { return v === null || v === undefined ? "not measured" : (v ? "yes" : "no") }
    function unavailableText(key) {
        const u = res && res.unavailable ? res.unavailable[key] : undefined
        return u ? " (" + u + ")" : ""
    }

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
                Label { text: "Resources"; font.pixelSize: 22; font.bold: true }
                Item { Layout.fillWidth: true }
                Button { text: "Refresh"; onClicked: bridge.refreshResources() }
            }

            Label {
                visible: !page.snap.resourcesReported
                text: "No diagnostics received yet. Press Refresh."
                color: "#5c6373"
            }

            Rectangle {
                visible: !!page.snap.resourcesReported
                Layout.fillWidth: true
                color: "white"
                radius: 8
                border.color: "#d9dce3"
                implicitHeight: grid.implicitHeight + 28

                GridLayout {
                    id: grid
                    anchors.fill: parent
                    anchors.margins: 14
                    columns: 2
                    columnSpacing: 22
                    rowSpacing: 8

                    Label { text: "System RAM"; color: "#5c6373" }
                    Label { text: page.show(res ? res.system_ram_gib : null, " GiB") }

                    Label { text: "GPU"; color: "#5c6373" }
                    Label {
                        text: {
                            if (!res || res.gpus === null || res.gpus === undefined)
                                return "not measured" + page.unavailableText("gpu")
                            if (res.gpus.length === 0) return "no NVIDIA GPU reported"
                            return res.gpus.map(function (g) { return g.name + " · " + g.vram_total_gib + " GiB VRAM" }).join("\n")
                        }
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    Label { text: "CUDA available"; color: "#5c6373" }
                    Label { text: page.yesNo(res ? res.cuda_available : null) + page.unavailableText("cuda") }

                    Label { text: "Model weights location"; color: "#5c6373" }
                    Label {
                        text: res && res.model_weights_dir ? res.model_weights_dir : "not found locally"
                        wrapMode: Text.WrapAnywhere
                        Layout.fillWidth: true
                    }

                    Label { text: "Missing dependencies"; color: "#5c6373" }
                    Label {
                        text: {
                            const missing = (page.snap.backends || []).filter(function (b) { return b.installed === false })
                            if (missing.length === 0) return "none reported"
                            return missing.map(function (b) { return b.name }).join(", ")
                        }
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
