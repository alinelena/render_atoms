import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ApplicationWindow {
    id: win
    width: 1140
    height: 760
    minimumWidth: 940
    minimumHeight: 640
    visible: true
    title: "render_atoms — Blender Structure Renderer"
    color: "#f4f6f9"

    function resolveSwatchColor(name) {
        var s = (name || "").trim().toLowerCase()
        if (s === "studio" || s === "dark") return "#1e293b"
        if (s === "transparent") return "#e2e8f0"
        if (s === "white") return "#ffffff"
        if (s === "black") return "#000000"
        if (s.indexOf(",") >= 0) {
            var parts = s.split(",")
            if (parts.length === 3) {
                var r = parseInt(parts[0])
                var g = parseInt(parts[1])
                var b = parseInt(parts[2])
                if (!isNaN(r) && !isNaN(g) && !isNaN(b))
                    return Qt.rgba(r / 255.0, g / 255.0, b / 255.0, 1.0)
            }
        }
        return s !== "" ? s : "#ffffff"
    }

    // Inline small reusable label for form rows
    component FormLabel: Label {
        font.pixelSize: 12
        font.weight: Font.Medium
        color: "#334155"
        Layout.alignment: Qt.AlignVCenter
        Layout.preferredWidth: 102
    }

    component SectionHeading: Label {
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 0.6
        color: "#64748b"
        Layout.topMargin: 8
        Layout.bottomMargin: 2
    }

    FileDialog {
        id: inputDialog
        title: "Select Structure File"
        nameFilters: ["Structure files (*.cif *.extxyz *.xyz)", "All files (*)"]
        onAccepted: ctrl.inputFile = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: outputDialog
        title: "Choose Output Path"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Images / Video (*.png *.svg *.mp4 *.gif *.webm)", "All files (*)"]
        onAccepted: ctrl.outputFile = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: svgDialog
        title: "Choose SVG Output Path"
        fileMode: FileDialog.SaveFile
        nameFilters: ["SVG files (*.svg)", "All files (*)"]
        onAccepted: ctrl.svgOut = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: loadCfgDialog
        title: "Load Configuration File"
        nameFilters: ["Config files (*.yaml *.yml *.toml *.json)", "All files (*)"]
        onAccepted: ctrl.loadConfig(selectedFile.toString())
    }

    FileDialog {
        id: saveCfgDialog
        title: "Save Configuration File"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "yaml"
        nameFilters: ["YAML config (*.yaml *.yml)", "JSON config (*.json)", "All files (*)"]
        onAccepted: ctrl.saveConfig(selectedFile.toString())
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 12

        // ============================================================
        // LEFT COLUMN: Tabbed controls + action bar
        // ============================================================
        Rectangle {
            Layout.preferredWidth: 448
            Layout.fillHeight: true
            color: "#ffffff"
            radius: 10
            border.color: "#e2e8f0"
            border.width: 1

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                // Header bar
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 46
                    color: "#ffffff"
                    radius: 10

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16
                        anchors.rightMargin: 16
                        spacing: 8

                        Label {
                            text: "render_atoms"
                            font.pixelSize: 16
                            font.weight: Font.Bold
                            color: "#0f172a"
                        }
                        Label {
                            text: "Blender Controls"
                            font.pixelSize: 12
                            color: "#64748b"
                            Layout.fillWidth: true
                        }
                        Label {
                            text: ctrl.statusText
                            font.pixelSize: 11
                            font.weight: Font.Medium
                            color: ctrl.isRendering ? "#2563eb" : "#475569"
                        }
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 1
                        color: "#e2e8f0"
                    }
                }

                // Tab bar
                TabBar {
                    id: tabBar
                    Layout.fillWidth: true
                    currentIndex: 0
                    background: Rectangle { color: "#f8fafc" }

                    TabButton { text: "Structure"; font.pixelSize: 12 }
                    TabButton { text: "Style"; font.pixelSize: 12 }
                    TabButton { text: "Camera"; font.pixelSize: 12 }
                    TabButton { text: "Lights"; font.pixelSize: 12 }
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: 1
                    color: "#e2e8f0"
                }

                // Tab contents
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: tabBar.currentIndex

                    // ---- TAB 0: STRUCTURE ----
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: structCol.implicitHeight + 24
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        ColumnLayout {
                            id: structCol
                            width: parent.width - 28
                            x: 14
                            y: 12
                            spacing: 8

                            SectionHeading { text: "Files" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Input file" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.inputFile
                                    placeholderText: "MOF-5.cif"
                                    onTextEdited: ctrl.inputFile = text
                                }
                                Button {
                                    text: "Browse"
                                    onClicked: inputDialog.open()
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Output" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.outputFile
                                    placeholderText: "Auto (<stem>_render.png / .mp4)"
                                    onTextEdited: ctrl.outputFile = text
                                }
                                Button {
                                    text: "Browse"
                                    onClicked: outputDialog.open()
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "SVG output" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.svgOut
                                    placeholderText: "Optional Line Art SVG path"
                                    onTextEdited: ctrl.svgOut = text
                                }
                                Button {
                                    text: "Browse"
                                    onClicked: svgDialog.open()
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 14
                                CheckBox {
                                    text: "SVG only"
                                    checked: ctrl.svgOnly
                                    onToggled: ctrl.svgOnly = checked
                                }
                                CheckBox {
                                    text: "Save .blend"
                                    checked: ctrl.saveBlend
                                    onToggled: ctrl.saveBlend = checked
                                }
                                CheckBox {
                                    text: "Unit cell"
                                    checked: ctrl.unitCell
                                    onToggled: ctrl.unitCell = checked
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                visible: ctrl.saveBlend
                                FormLabel { text: "Blend path" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.blendOut
                                    placeholderText: "Auto (<stem>.blend)"
                                    onTextEdited: ctrl.blendOut = text
                                }
                            }

                            SectionHeading { text: "Periodic Boundary & Bonds" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Boundary" }
                                ComboBox {
                                    id: boundaryCombo
                                    Layout.fillWidth: true
                                    model: ctrl.boundaryModes
                                    currentIndex: Math.max(0, ctrl.boundaryModes.indexOf(ctrl.boundary))
                                    onActivated: function(idx) { ctrl.boundary = ctrl.boundaryModes[idx] }
                                    Binding { target: boundaryCombo; property: "currentIndex"; value: Math.max(0, ctrl.boundaryModes.indexOf(ctrl.boundary)) }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Bond scale" }
                                Slider {
                                    id: bondScaleSlider
                                    Layout.fillWidth: true
                                    from: 0.8
                                    to: 1.6
                                    stepSize: 0.05
                                    value: ctrl.bondScale
                                    onMoved: ctrl.bondScale = Math.round(value * 100) / 100
                                    Binding { target: bondScaleSlider; property: "value"; value: ctrl.bondScale; when: !bondScaleSlider.pressed }
                                }
                                Label {
                                    text: ctrl.bondScale.toFixed(2)
                                    Layout.preferredWidth: 38
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Repeat (a,b,c)" }
                                SpinBox {
                                    from: 1; to: 10
                                    value: ctrl.repeatX
                                    Layout.fillWidth: true
                                    onValueModified: ctrl.repeatX = value
                                }
                                SpinBox {
                                    from: 1; to: 10
                                    value: ctrl.repeatY
                                    Layout.fillWidth: true
                                    onValueModified: ctrl.repeatY = value
                                }
                                SpinBox {
                                    from: 1; to: 10
                                    value: ctrl.repeatZ
                                    Layout.fillWidth: true
                                    onValueModified: ctrl.repeatZ = value
                                }
                            }

                            SectionHeading { text: "Trajectory / Frames" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Frame slice" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.frameSpec
                                    placeholderText: "All (or e.g. 0, 0:20:2)"
                                    onTextEdited: ctrl.frameSpec = text
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "FPS" }
                                SpinBox {
                                    from: 1; to: 120
                                    value: Math.round(ctrl.fps)
                                    Layout.preferredWidth: 96
                                    onValueModified: ctrl.fps = value
                                }
                                Item { Layout.fillWidth: true }
                                CheckBox {
                                    text: "Save independent frames"
                                    checked: ctrl.saveFrames
                                    onToggled: ctrl.saveFrames = checked
                                }
                            }
                        }
                    }

                    // ---- TAB 1: STYLE ----
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: styleCol.implicitHeight + 24
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        ColumnLayout {
                            id: styleCol
                            width: parent.width - 28
                            x: 14
                            y: 12
                            spacing: 10

                            SectionHeading { text: "Representation, Palette & Materials" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Representation" }
                                ComboBox {
                                    id: representationCombo
                                    objectName: "representationCombo"
                                    Layout.fillWidth: true
                                    model: ctrl.representationStyles
                                    currentIndex: Math.max(0, ctrl.representationStyles.indexOf(ctrl.representation))
                                    onActivated: function(idx) { ctrl.representation = ctrl.representationStyles[idx] }
                                    Binding { target: representationCombo; property: "currentIndex"; value: Math.max(0, ctrl.representationStyles.indexOf(ctrl.representation)) }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Color scheme" }
                                ComboBox {
                                    id: colorSchemeCombo
                                    Layout.fillWidth: true
                                    model: ctrl.colorSchemes
                                    currentIndex: Math.max(0, ctrl.colorSchemes.indexOf(ctrl.colorScheme))
                                    onActivated: function(idx) { ctrl.colorScheme = ctrl.colorSchemes[idx] }
                                    Binding { target: colorSchemeCombo; property: "currentIndex"; value: Math.max(0, ctrl.colorSchemes.indexOf(ctrl.colorScheme)) }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Material" }
                                ComboBox {
                                    id: materialCombo
                                    objectName: "materialCombo"
                                    Layout.fillWidth: true
                                    model: ctrl.materialPresets
                                    currentIndex: Math.max(0, ctrl.materialPresets.indexOf(ctrl.material))
                                    onActivated: function(idx) { ctrl.material = ctrl.materialPresets[idx] }
                                    Binding { target: materialCombo; property: "currentIndex"; value: Math.max(0, ctrl.materialPresets.indexOf(ctrl.material)) }
                                }
                            }

                            SectionHeading { text: "Background" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Color" }
                                Rectangle {
                                    Layout.preferredWidth: 26
                                    Layout.preferredHeight: 26
                                    radius: 5
                                    border.color: "#cbd5e1"
                                    border.width: 1
                                    color: win.resolveSwatchColor(ctrl.bgColor)
                                }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.bgColor
                                    placeholderText: "white, #1e293b, studio, transparent"
                                    onTextEdited: ctrl.bgColor = text
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                Item { Layout.preferredWidth: 102 }
                                Button {
                                    text: "White"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.bgColor = "white"
                                }
                                Button {
                                    text: "Black"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.bgColor = "black"
                                }
                                Button {
                                    text: "Studio"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.bgColor = "studio"
                                }
                                Button {
                                    text: "Alpha"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.bgColor = "transparent"
                                }
                            }

                            SectionHeading { text: "Per-Element Overrides" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Atom colors" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.atomColors
                                    placeholderText: "e.g. Zn=#2563eb, O=#dc2626"
                                    onTextEdited: ctrl.atomColors = text
                                }
                            }

                            Label {
                                text: "Comma-separated EL=COLOR entries using named colors, #RRGGBB, or r,g,b."
                                font.pixelSize: 11
                                color: "#64748b"
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                                Layout.leftMargin: 108
                            }

                            SectionHeading { text: "Live Preview" }

                            CheckBox {
                                text: "Reflect materials in VTK preview (PBR + studio IBL)"
                                checked: ctrl.reflectMaterials
                                onToggled: ctrl.reflectMaterials = checked
                            }
                        }
                    }

                    // ---- TAB 2: CAMERA ----
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: camCol.implicitHeight + 24
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        ColumnLayout {
                            id: camCol
                            width: parent.width - 28
                            x: 14
                            y: 12
                            spacing: 8

                            SectionHeading { text: "Projection" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Mode" }
                                ComboBox {
                                    id: projectionCombo
                                    Layout.fillWidth: true
                                    model: ctrl.projectionModes
                                    currentIndex: Math.max(0, ctrl.projectionModes.indexOf(ctrl.projection))
                                    onActivated: function(idx) { ctrl.projection = ctrl.projectionModes[idx] }
                                    Binding { target: projectionCombo; property: "currentIndex"; value: Math.max(0, ctrl.projectionModes.indexOf(ctrl.projection)) }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Zoom" }
                                Slider {
                                    id: zoomSlider
                                    objectName: "zoomSlider"
                                    Layout.fillWidth: true
                                    from: 0.25; to: 6.0; stepSize: 0.05
                                    value: ctrl.zoom
                                    onMoved: ctrl.zoom = Math.round(value * 100) / 100
                                    Binding { target: zoomSlider; property: "value"; value: ctrl.zoom; when: !zoomSlider.pressed }
                                }
                                TextField {
                                    Layout.preferredWidth: 56
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 11
                                    text: ctrl.zoom.toFixed(2)
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v) && v > 0) ctrl.zoom = Math.max(0.25, Math.min(10.0, v))
                                    }
                                }
                            }

                            SectionHeading { text: "Rotation (degrees)" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Rotate X" }
                                Slider {
                                    id: rxSlider
                                    objectName: "rxSlider"
                                    Layout.fillWidth: true
                                    from: -180; to: 180; stepSize: 0.5
                                    value: ctrl.rx
                                    onMoved: ctrl.rx = Math.round(value * 10) / 10
                                    Binding { target: rxSlider; property: "value"; value: ctrl.rx; when: !rxSlider.pressed }
                                }
                                TextField {
                                    Layout.preferredWidth: 56
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 11
                                    text: ctrl.rx.toFixed(1)
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v)) ctrl.rx = Math.max(-180, Math.min(180, v))
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Rotate Y" }
                                Slider {
                                    id: rySlider
                                    objectName: "rySlider"
                                    Layout.fillWidth: true
                                    from: -180; to: 180; stepSize: 0.5
                                    value: ctrl.ry
                                    onMoved: ctrl.ry = Math.round(value * 10) / 10
                                    Binding { target: rySlider; property: "value"; value: ctrl.ry; when: !rySlider.pressed }
                                }
                                TextField {
                                    Layout.preferredWidth: 56
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 11
                                    text: ctrl.ry.toFixed(1)
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v)) ctrl.ry = Math.max(-180, Math.min(180, v))
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Rotate Z" }
                                Slider {
                                    id: rzSlider
                                    objectName: "rzSlider"
                                    Layout.fillWidth: true
                                    from: -180; to: 180; stepSize: 0.5
                                    value: ctrl.rz
                                    onMoved: ctrl.rz = Math.round(value * 10) / 10
                                    Binding { target: rzSlider; property: "value"; value: ctrl.rz; when: !rzSlider.pressed }
                                }
                                TextField {
                                    Layout.preferredWidth: 56
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 11
                                    text: ctrl.rz.toFixed(1)
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v)) ctrl.rz = Math.max(-180, Math.min(180, v))
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 5
                                Button {
                                    text: "VESTA"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyRotationPreset(0, 0, 0)
                                }
                                Button {
                                    text: "3/4"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyRotationPreset(22, -32, 0)
                                }
                                Button {
                                    text: "a-axis"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyRotationPreset(0, -90, 0)
                                }
                                Button {
                                    text: "b-axis"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyRotationPreset(90, 0, 0)
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "View dir" }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.viewDirX.toString()
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v)) ctrl.viewDirX = v
                                    }
                                }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.viewDirY.toString()
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v)) ctrl.viewDirY = v
                                    }
                                }
                                TextField {
                                    Layout.fillWidth: true
                                    text: ctrl.viewDirZ.toString()
                                    onEditingFinished: {
                                        var v = parseFloat(text)
                                        if (!isNaN(v)) ctrl.viewDirZ = v
                                    }
                                }
                            }

                            SectionHeading { text: "Resolution & Sampling" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Width × Height" }
                                SpinBox {
                                    from: 64; to: 7680; stepSize: 64; editable: true
                                    value: ctrl.width
                                    Layout.fillWidth: true
                                    onValueModified: ctrl.width = value
                                }
                                Label { text: "×"; color: "#64748b" }
                                SpinBox {
                                    from: 64; to: 7680; stepSize: 64; editable: true
                                    value: ctrl.height
                                    Layout.fillWidth: true
                                    onValueModified: ctrl.height = value
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                Item { Layout.preferredWidth: 102 }
                                Button {
                                    text: "800×600"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyResolutionPreset(800, 600)
                                }
                                Button {
                                    text: "1440²"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyResolutionPreset(1440, 1440)
                                }
                                Button {
                                    text: "1920×1080"
                                    Layout.fillWidth: true
                                    onClicked: ctrl.applyResolutionPreset(1920, 1080)
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Samples" }
                                SpinBox {
                                    from: 1; to: 2048; stepSize: 8; editable: true
                                    value: ctrl.samples
                                    Layout.preferredWidth: 120
                                    onValueModified: ctrl.samples = value
                                }
                                Item { Layout.fillWidth: true }
                            }
                        }
                    }

                    // ---- TAB 3: LIGHTS ----
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: lightsCol.implicitHeight + 24
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        ColumnLayout {
                            id: lightsCol
                            width: parent.width - 28
                            x: 14
                            y: 12
                            spacing: 7

                            SectionHeading { text: "Light Rig" }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Preset" }
                                ComboBox {
                                    id: lightPresetCombo
                                    Layout.fillWidth: true
                                    model: ctrl.lightPresets
                                    currentIndex: Math.max(0, ctrl.lightPresets.indexOf(ctrl.lightPreset))
                                    onActivated: function(idx) { ctrl.lightPreset = ctrl.lightPresets[idx] }
                                    Binding { target: lightPresetCombo; property: "currentIndex"; value: Math.max(0, ctrl.lightPresets.indexOf(ctrl.lightPreset)) }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Energy" }
                                Slider {
                                    id: lightEnergySlider
                                    Layout.fillWidth: true
                                    from: 0.0; to: 3.0; stepSize: 0.05
                                    value: ctrl.lightEnergy
                                    onMoved: ctrl.lightEnergy = Math.round(value * 100) / 100
                                    Binding { target: lightEnergySlider; property: "value"; value: ctrl.lightEnergy; when: !lightEnergySlider.pressed }
                                }
                                Label {
                                    text: ctrl.lightEnergy.toFixed(2) + "×"
                                    Layout.preferredWidth: 46
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Azimuth" }
                                Slider {
                                    id: lightAzSlider
                                    objectName: "lightAzSlider"
                                    Layout.fillWidth: true
                                    from: -180; to: 180; stepSize: 1
                                    value: ctrl.lightAzimuth
                                    onMoved: ctrl.lightAzimuth = Math.round(value * 10) / 10
                                    Binding { target: lightAzSlider; property: "value"; value: ctrl.lightAzimuth; when: !lightAzSlider.pressed }
                                }
                                Label {
                                    text: ctrl.lightAzimuth.toFixed(0) + "°"
                                    Layout.preferredWidth: 46
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Elevation" }
                                Slider {
                                    id: lightElSlider
                                    objectName: "lightElSlider"
                                    Layout.fillWidth: true
                                    from: -90; to: 90; stepSize: 1
                                    value: ctrl.lightElevation
                                    onMoved: ctrl.lightElevation = Math.round(value * 10) / 10
                                    Binding { target: lightElSlider; property: "value"; value: ctrl.lightElevation; when: !lightElSlider.pressed }
                                }
                                Label {
                                    text: ctrl.lightElevation.toFixed(0) + "°"
                                    Layout.preferredWidth: 46
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Softbox size" }
                                Slider {
                                    id: lightSizeSlider
                                    Layout.fillWidth: true
                                    from: 0.2; to: 3.0; stepSize: 0.1
                                    value: ctrl.lightSize
                                    onMoved: ctrl.lightSize = Math.round(value * 100) / 100
                                    Binding { target: lightSizeSlider; property: "value"; value: ctrl.lightSize; when: !lightSizeSlider.pressed }
                                }
                                Label {
                                    text: ctrl.lightSize.toFixed(1) + "×"
                                    Layout.preferredWidth: 46
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Exposure (EV)" }
                                Slider {
                                    id: exposureSlider
                                    Layout.fillWidth: true
                                    from: -2.0; to: 2.0; stepSize: 0.05
                                    value: ctrl.exposure
                                    onMoved: ctrl.exposure = Math.round(value * 100) / 100
                                    Binding { target: exposureSlider; property: "value"; value: ctrl.exposure; when: !exposureSlider.pressed }
                                }
                                Label {
                                    text: ctrl.exposure.toFixed(2)
                                    Layout.preferredWidth: 46
                                    horizontalAlignment: Text.AlignRight
                                    font.family: "monospace"
                                    font.pixelSize: 12
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                FormLabel { text: "Env strength" }
                                TextField {
                                    Layout.preferredWidth: 92
                                    text: ctrl.envStrength
                                    placeholderText: "preset"
                                    onTextEdited: ctrl.envStrength = text
                                }
                                Item { Layout.fillWidth: true }
                                CheckBox {
                                    text: "Cast shadows"
                                    checked: ctrl.shadows
                                    onToggled: ctrl.shadows = checked
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 10
                                CheckBox {
                                    text: "Reflect lights in VTK"
                                    font.pixelSize: 11
                                    checked: ctrl.reflectLights
                                    onToggled: ctrl.reflectLights = checked
                                }
                                CheckBox {
                                    text: "Show light positions"
                                    font.pixelSize: 11
                                    checked: ctrl.showLights
                                    onToggled: ctrl.showLights = checked
                                }
                            }

                            SectionHeading { text: "Per-Light Overrides (optional)" }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: 4
                                columnSpacing: 5
                                rowSpacing: 6

                                Label { text: "Slot"; font.pixelSize: 11; color: "#64748b"; Layout.preferredWidth: 32 }
                                Label { text: "Energy"; font.pixelSize: 11; color: "#64748b"; Layout.preferredWidth: 68 }
                                Label { text: "Color"; font.pixelSize: 11; color: "#64748b"; Layout.fillWidth: true }
                                Label { text: "Pos (x,y,z)"; font.pixelSize: 11; color: "#64748b"; Layout.preferredWidth: 116 }

                                Label { text: "Key"; font.pixelSize: 12; color: "#334155" }
                                TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: ctrl.keyEnergy; placeholderText: "def"; onTextEdited: ctrl.keyEnergy = text }
                                TextField { Layout.fillWidth: true; font.pixelSize: 11; text: ctrl.keyColor; placeholderText: "#ffe0b2"; onTextEdited: ctrl.keyColor = text }
                                TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: ctrl.keyPos; placeholderText: "2, 1.8, 2.2"; onTextEdited: ctrl.keyPos = text }

                                Label { text: "Fill"; font.pixelSize: 12; color: "#334155" }
                                TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: ctrl.fillEnergy; placeholderText: "def"; onTextEdited: ctrl.fillEnergy = text }
                                TextField { Layout.fillWidth: true; font.pixelSize: 11; text: ctrl.fillColor; placeholderText: "#80bfff"; onTextEdited: ctrl.fillColor = text }
                                TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: ctrl.fillPos; placeholderText: "-2.2, -0.4, 1.6"; onTextEdited: ctrl.fillPos = text }

                                Label { text: "Rim"; font.pixelSize: 12; color: "#334155" }
                                TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: ctrl.rimEnergy; placeholderText: "def"; onTextEdited: ctrl.rimEnergy = text }
                                TextField { Layout.fillWidth: true; font.pixelSize: 11; text: ctrl.rimColor; placeholderText: "#ffffff"; onTextEdited: ctrl.rimColor = text }
                                TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: ctrl.rimPos; placeholderText: "-1.4, 2, -2.2"; onTextEdited: ctrl.rimPos = text }

                                Label { text: "Top"; font.pixelSize: 12; color: "#334155" }
                                TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: ctrl.topEnergy; placeholderText: "def"; onTextEdited: ctrl.topEnergy = text }
                                TextField { Layout.fillWidth: true; font.pixelSize: 11; text: ctrl.topColor; placeholderText: "#f0f7ff"; onTextEdited: ctrl.topColor = text }
                                TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: ctrl.topPos; placeholderText: "0, 2.8, 0.6"; onTextEdited: ctrl.topPos = text }
                            }
                        }
                    }
                }

                // Validation / runtime error banner
                Rectangle {
                    Layout.fillWidth: true
                    Layout.leftMargin: 10
                    Layout.rightMargin: 10
                    Layout.bottomMargin: 6
                    visible: ctrl.errorText !== ""
                    color: "#fef2f2"
                    border.color: "#fecaca"
                    border.width: 1
                    radius: 6
                    implicitHeight: errLbl.implicitHeight + 14

                    Label {
                        id: errLbl
                        anchors.fill: parent
                        anchors.margins: 7
                        text: ctrl.errorText
                        color: "#b91c1c"
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: 1
                    color: "#e2e8f0"
                }

                // Bottom action bar
                RowLayout {
                    Layout.fillWidth: true
                    Layout.margins: 10
                    spacing: 6

                    Button {
                        text: "Load"
                        onClicked: loadCfgDialog.open()
                    }
                    Button {
                        text: "Save"
                        onClicked: saveCfgDialog.open()
                    }
                    Button {
                        text: "Reset"
                        onClicked: ctrl.resetDefaults()
                    }
                    Item { Layout.fillWidth: true }
                    Button {
                        id: renderBtn
                        text: ctrl.isRendering ? "Cancel" : "Render"
                        Layout.preferredWidth: 116
                        Layout.preferredHeight: 34
                        contentItem: Text {
                            text: renderBtn.text
                            color: "#ffffff"
                            font.pixelSize: 13
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            radius: 7
                            color: ctrl.isRendering
                                   ? (renderBtn.down ? "#991b1b" : (renderBtn.hovered ? "#b91c1c" : "#dc2626"))
                                   : (renderBtn.down ? "#1d4ed8" : (renderBtn.hovered ? "#1e40af" : "#2563eb"))
                        }
                        onClicked: ctrl.isRendering ? ctrl.cancelRender() : ctrl.startRender()
                    }
                }
            }
        }

        // ============================================================
        // RIGHT COLUMN: Preview, CLI command, Log console
        // ============================================================
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            // Preview card
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: "#ffffff"
                radius: 10
                border.color: "#e2e8f0"
                border.width: 1

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        Layout.leftMargin: 14
                        Layout.rightMargin: 10
                        spacing: 8

                        Label {
                            text: "Preview"
                            font.pixelSize: 13
                            font.weight: Font.DemiBold
                            color: "#0f172a"
                        }

                        // Compact Live (VTK) | Blender toggle
                        Rectangle {
                            color: "#f1f5f9"
                            radius: 6
                            border.color: "#cbd5e1"
                            border.width: 1
                            implicitHeight: 26
                            implicitWidth: toggleRow.implicitWidth + 4

                            RowLayout {
                                id: toggleRow
                                anchors.centerIn: parent
                                spacing: 2

                                Rectangle {
                                    implicitHeight: 22
                                    implicitWidth: liveLbl.implicitWidth + 16
                                    radius: 4
                                    opacity: ctrl.vtkAvailable ? 1.0 : 0.45
                                    color: ctrl.previewMode === "live" ? "#2563eb" : "transparent"

                                    Label {
                                        id: liveLbl
                                        anchors.centerIn: parent
                                        text: "Live (VTK)"
                                        font.pixelSize: 11
                                        font.weight: Font.Medium
                                        color: ctrl.previewMode === "live" ? "#ffffff" : "#334155"
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        enabled: ctrl.vtkAvailable
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: ctrl.previewMode = "live"
                                    }
                                }

                                Rectangle {
                                    implicitHeight: 22
                                    implicitWidth: blenderLbl.implicitWidth + 16
                                    radius: 4
                                    color: ctrl.previewMode === "blender" ? "#2563eb" : "transparent"

                                    Label {
                                        id: blenderLbl
                                        anchors.centerIn: parent
                                        text: "Blender"
                                        font.pixelSize: 11
                                        font.weight: Font.Medium
                                        color: ctrl.previewMode === "blender" ? "#ffffff" : "#334155"
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: ctrl.previewMode = "blender"
                                    }
                                }
                            }
                        }

                        // Quick VTK preview overlay pills (Mat | Lights | Pos)
                        RowLayout {
                            spacing: 4
                            visible: ctrl.previewMode === "live" && ctrl.vtkAvailable

                            Rectangle {
                                implicitHeight: 22
                                implicitWidth: matPillLbl.implicitWidth + 12
                                radius: 4
                                color: ctrl.reflectMaterials ? "#dbeafe" : "#f1f5f9"
                                border.color: ctrl.reflectMaterials ? "#60a5fa" : "#cbd5e1"
                                border.width: 1
                                Label {
                                    id: matPillLbl
                                    anchors.centerIn: parent
                                    text: "Mat"
                                    font.pixelSize: 10
                                    font.weight: Font.Medium
                                    color: ctrl.reflectMaterials ? "#1d4ed8" : "#64748b"
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: ctrl.reflectMaterials = !ctrl.reflectMaterials
                                }
                            }

                            Rectangle {
                                implicitHeight: 22
                                implicitWidth: ltPillLbl.implicitWidth + 12
                                radius: 4
                                color: ctrl.reflectLights ? "#dbeafe" : "#f1f5f9"
                                border.color: ctrl.reflectLights ? "#60a5fa" : "#cbd5e1"
                                border.width: 1
                                Label {
                                    id: ltPillLbl
                                    anchors.centerIn: parent
                                    text: "Lights"
                                    font.pixelSize: 10
                                    font.weight: Font.Medium
                                    color: ctrl.reflectLights ? "#1d4ed8" : "#64748b"
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: ctrl.reflectLights = !ctrl.reflectLights
                                }
                            }

                            Rectangle {
                                implicitHeight: 22
                                implicitWidth: posPillLbl.implicitWidth + 12
                                radius: 4
                                color: ctrl.showLights ? "#fef3c7" : "#f1f5f9"
                                border.color: ctrl.showLights ? "#f59e0b" : "#cbd5e1"
                                border.width: 1
                                Label {
                                    id: posPillLbl
                                    anchors.centerIn: parent
                                    text: "Light Pos"
                                    font.pixelSize: 10
                                    font.weight: Font.Medium
                                    color: ctrl.showLights ? "#b45309" : "#64748b"
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: ctrl.showLights = !ctrl.showLights
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }

                        Label {
                            text: ctrl.representation + " · " + ctrl.projection + " · " + ctrl.colorScheme + " · " + ctrl.material + " · " + ctrl.lightPreset
                            font.pixelSize: 11
                            color: "#64748b"
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        height: 1
                        color: "#e2e8f0"
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 10
                            radius: 6
                            color: "#f8fafc"
                            border.color: "#e2e8f0"
                            border.width: 1

                            // Live VTK interactive preview
                            Image {
                                id: liveImg
                                anchors.fill: parent
                                anchors.margins: 8
                                source: ctrl.livePreviewSource
                                fillMode: Image.PreserveAspectFit
                                cache: false
                                asynchronous: false
                                smooth: true
                                visible: ctrl.previewMode === "live" && ctrl.livePreviewSource !== ""
                            }

                            MouseArea {
                                id: liveDragArea
                                anchors.fill: parent
                                visible: ctrl.previewMode === "live" && ctrl.vtkAvailable
                                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                property real lastX: 0
                                property real lastY: 0
                                onPressed: function(mouse) {
                                    lastX = mouse.x
                                    lastY = mouse.y
                                }
                                onPositionChanged: function(mouse) {
                                    if (!pressed) return
                                    var dx = mouse.x - lastX
                                    var dy = mouse.y - lastY
                                    lastX = mouse.x
                                    lastY = mouse.y
                                    if ((mouse.modifiers & Qt.AltModifier) !== 0) {
                                        ctrl.dragLights(dx, dy)
                                    } else {
                                        var roll = (mouse.modifiers & Qt.ShiftModifier) !== 0
                                        ctrl.dragRotate(dx, dy, roll)
                                    }
                                }
                                onDoubleClicked: ctrl.applyRotationPreset(0, 0, 0)
                                onWheel: function(wheel) {
                                    var dy = wheel.angleDelta.y
                                    if (dy !== 0) {
                                        ctrl.zoomBy(dy > 0 ? 1.12 : 1.0 / 1.12)
                                    }
                                }
                            }

                            Rectangle {
                                anchors.left: parent.left
                                anchors.bottom: parent.bottom
                                anchors.margins: 10
                                visible: ctrl.previewMode === "live" && ctrl.liveInfoText !== ""
                                color: "#d9ffffff"
                                border.color: "#cbd5e1"
                                border.width: 1
                                radius: 5
                                implicitHeight: livePillLbl.implicitHeight + 8
                                implicitWidth: livePillLbl.implicitWidth + 14

                                Label {
                                    id: livePillLbl
                                    anchors.centerIn: parent
                                    text: ctrl.liveInfoText + "  ·  Rot (" + ctrl.rx.toFixed(0) + "°, " + ctrl.ry.toFixed(0) + "°, " + ctrl.rz.toFixed(0) + "°)  ·  Drag: rotate · Shift: roll · Alt: lights · Scroll: zoom"
                                    font.pixelSize: 10
                                    color: "#334155"
                                }
                            }

                            // Compact zoom control pill (bottom-right)
                            Rectangle {
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.margins: 10
                                visible: ctrl.previewMode === "live" && ctrl.vtkAvailable
                                color: "#e6ffffff"
                                border.color: "#cbd5e1"
                                border.width: 1
                                radius: 5
                                implicitHeight: 24
                                implicitWidth: zoomPillRow.implicitWidth + 6

                                RowLayout {
                                    id: zoomPillRow
                                    anchors.centerIn: parent
                                    spacing: 2

                                    Rectangle {
                                        implicitWidth: 22; implicitHeight: 20; radius: 3
                                        color: zOutMa.pressed ? "#cbd5e1" : (zOutMa.containsMouse ? "#e2e8f0" : "transparent")
                                        Label { anchors.centerIn: parent; text: "−"; font.pixelSize: 13; font.weight: Font.Bold; color: "#334155" }
                                        MouseArea {
                                            id: zOutMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: ctrl.zoomBy(1.0 / 1.2)
                                        }
                                    }
                                    Rectangle {
                                        implicitWidth: zPctLbl.implicitWidth + 10; implicitHeight: 20; radius: 3
                                        color: zRstMa.pressed ? "#cbd5e1" : (zRstMa.containsMouse ? "#e2e8f0" : "transparent")
                                        Label {
                                            id: zPctLbl; anchors.centerIn: parent
                                            text: Math.round(ctrl.zoom * 100) + "%"
                                            font.family: "monospace"; font.pixelSize: 10; color: "#334155"
                                        }
                                        MouseArea {
                                            id: zRstMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: ctrl.resetZoom()
                                        }
                                    }
                                    Rectangle {
                                        implicitWidth: 22; implicitHeight: 20; radius: 3
                                        color: zInMa.pressed ? "#cbd5e1" : (zInMa.containsMouse ? "#e2e8f0" : "transparent")
                                        Label { anchors.centerIn: parent; text: "+"; font.pixelSize: 13; font.weight: Font.Bold; color: "#334155" }
                                        MouseArea {
                                            id: zInMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: ctrl.zoomBy(1.2)
                                        }
                                    }
                                }
                            }

                            // Blender rendered preview
                            Image {
                                id: previewImg
                                anchors.fill: parent
                                anchors.margins: 8
                                source: ctrl.previewSource
                                fillMode: Image.PreserveAspectFit
                                cache: false
                                asynchronous: true
                                visible: ctrl.previewMode === "blender" && ctrl.previewSource !== ""
                            }

                            ColumnLayout {
                                anchors.centerIn: parent
                                spacing: 6
                                visible: ((ctrl.previewMode === "blender" && ctrl.previewSource === "")
                                          || (ctrl.previewMode === "live" && ctrl.livePreviewSource === ""))
                                         && !ctrl.isRendering

                                Label {
                                    text: ctrl.previewMode === "live"
                                          ? (ctrl.inputFile !== "" ? "Loading live preview…" : "No live preview yet")
                                          : "No Blender render yet"
                                    font.pixelSize: 15
                                    font.weight: Font.DemiBold
                                    color: "#475569"
                                    Layout.alignment: Qt.AlignHCenter
                                }
                                Label {
                                    text: ctrl.previewMode === "live"
                                          ? (ctrl.inputFile !== ""
                                             ? "Preparing structure geometry and shaders in the background."
                                             : "Select a valid structure file to preview with VTK.")
                                          : "Adjust options on the left and click Render."
                                    font.pixelSize: 12
                                    color: "#94a3b8"
                                    Layout.alignment: Qt.AlignHCenter
                                }
                            }

                            Rectangle {
                                anchors.fill: parent
                                radius: 6
                                color: "#ccffffff"
                                visible: ctrl.isRendering

                                ColumnLayout {
                                    anchors.centerIn: parent
                                    spacing: 10

                                    BusyIndicator {
                                        running: ctrl.isRendering
                                        Layout.alignment: Qt.AlignHCenter
                                    }
                                    Label {
                                        text: ctrl.statusText
                                        font.pixelSize: 13
                                        font.weight: Font.Medium
                                        color: "#1e293b"
                                        Layout.alignment: Qt.AlignHCenter
                                    }
                                }
                            }
                        }
                    }

                    // Multi-frame trajectory playback bar (shown only when >1 frame in Live VTK mode)
                    Rectangle {
                        Layout.fillWidth: true
                        height: 1
                        color: "#e2e8f0"
                        visible: ctrl.previewMode === "live" && ctrl.frameCount > 1
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 42
                        Layout.leftMargin: 12
                        Layout.rightMargin: 12
                        spacing: 6
                        visible: ctrl.previewMode === "live" && ctrl.frameCount > 1

                        Button {
                            text: "|<"
                            Layout.preferredWidth: 34
                            Layout.preferredHeight: 28
                            font.family: "monospace"
                            font.pixelSize: 11
                            onClicked: ctrl.firstFrame()
                        }
                        Button {
                            text: "<"
                            Layout.preferredWidth: 30
                            Layout.preferredHeight: 28
                            font.family: "monospace"
                            font.pixelSize: 12
                            onClicked: ctrl.stepFrame(-1)
                        }
                        Button {
                            id: playBtn
                            text: ctrl.isPlaying ? "Pause" : "Play"
                            Layout.preferredWidth: 64
                            Layout.preferredHeight: 28
                            contentItem: Text {
                                text: playBtn.text
                                color: "#ffffff"
                                font.pixelSize: 12
                                font.weight: Font.DemiBold
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                            background: Rectangle {
                                radius: 5
                                color: ctrl.isPlaying
                                       ? (playBtn.down ? "#b45309" : (playBtn.hovered ? "#c2410c" : "#d97706"))
                                       : (playBtn.down ? "#1d4ed8" : (playBtn.hovered ? "#1e40af" : "#2563eb"))
                            }
                            onClicked: ctrl.togglePlay()
                        }
                        Button {
                            text: ">"
                            Layout.preferredWidth: 30
                            Layout.preferredHeight: 28
                            font.family: "monospace"
                            font.pixelSize: 12
                            onClicked: ctrl.stepFrame(1)
                        }
                        Button {
                            text: ">|"
                            Layout.preferredWidth: 34
                            Layout.preferredHeight: 28
                            font.family: "monospace"
                            font.pixelSize: 11
                            onClicked: ctrl.lastFrame()
                        }
                        Slider {
                            id: frameSlider
                            Layout.fillWidth: true
                            from: 0
                            to: Math.max(1, ctrl.frameCount - 1)
                            stepSize: 1
                            value: ctrl.currentFrame
                            onMoved: ctrl.seekFrame(Math.round(value))
                            Binding { target: frameSlider; property: "value"; value: ctrl.currentFrame; when: !frameSlider.pressed }
                        }
                        Label {
                            text: (ctrl.currentFrame + 1) + " / " + ctrl.frameCount
                            font.family: "monospace"
                            font.pixelSize: 11
                            color: "#334155"
                            Layout.preferredWidth: 54
                            horizontalAlignment: Text.AlignRight
                        }
                        CheckBox {
                            text: "Loop"
                            font.pixelSize: 11
                            checked: ctrl.loopPlayback
                            onToggled: ctrl.loopPlayback = checked
                        }
                    }
                }
            }

            // CLI command bar
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 46
                color: "#ffffff"
                radius: 10
                border.color: "#e2e8f0"
                border.width: 1

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 10
                    spacing: 8

                    Label {
                        text: "CLI"
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        color: "#64748b"
                    }
                    TextField {
                        Layout.fillWidth: true
                        text: ctrl.cliCommand
                        readOnly: true
                        selectByMouse: true
                        font.family: "monospace"
                        font.pixelSize: 11
                    }
                    Button {
                        text: "Copy"
                        onClicked: ctrl.copyCliCommand()
                    }
                }
            }

            // Log console card
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 165
                color: "#ffffff"
                radius: 10
                border.color: "#e2e8f0"
                border.width: 1

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        Layout.leftMargin: 12
                        Layout.rightMargin: 8

                        Label {
                            text: "Log"
                            font.pixelSize: 11
                            font.weight: Font.DemiBold
                            color: "#64748b"
                            Layout.fillWidth: true
                        }
                        ToolButton {
                            text: "Clear"
                            font.pixelSize: 11
                            onClicked: ctrl.clearLog()
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        height: 1
                        color: "#e2e8f0"
                    }

                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        TextArea {
                            id: logArea
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextArea.WrapAnywhere
                            font.family: "monospace"
                            font.pixelSize: 11
                            color: "#1e293b"
                            background: Rectangle { color: "#f8fafc" }
                            text: ctrl.logText
                            onTextChanged: cursorPosition = length
                        }
                    }
                }
            }
        }
    }
}
