import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ApplicationWindow {
    id: win
    readonly property var t: ctrl.uiThemeColors
    property bool quitting: false

    width: 1140
    height: 780
    minimumWidth: 760
    minimumHeight: 540
    visible: true
    title: "render_atoms — Blender Structure Renderer"
    color: win.t.windowBg

    palette.window: win.t.windowBg
    palette.windowText: win.t.textPrimary
    palette.base: win.t.inputBg
    palette.alternateBase: win.t.subtleBg
    palette.text: win.t.textPrimary
    palette.button: win.t.subtleBg
    palette.buttonText: win.t.textPrimary
    palette.highlight: win.t.accent
    palette.highlightedText: win.t.onAccent
    palette.placeholderText: win.t.placeholderText
    palette.mid: win.t.border
    palette.dark: win.t.divider

    onClosing: function(close) {
        win.quitting = true
        close.accepted = true
        structureWin.visible = false
        styleWin.visible = false
        cameraWin.visible = false
        lightsWin.visible = false
        logWin.visible = false
        ctrl.requestQuit()
    }

    function toggleToolWindow(w) {
        if (w.visible) {
            w.cancelAndClose()
        } else {
            w.openPanel()
        }
    }

    function toggleLogWindow() {
        if (logWin.visible) {
            logWin.visible = false
        } else {
            logWin.show()
            logWin.raise()
            logWin.requestActivate()
        }
    }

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

    // Inline reusable label for form rows
    component FormLabel: Label {
        font.pixelSize: 12
        font.weight: Font.Medium
        color: win.t.textSecondary
        Layout.alignment: Qt.AlignVCenter
        Layout.preferredWidth: 102
    }

    component SectionHeading: Label {
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 0.6
        color: win.t.textMuted
        Layout.topMargin: 8
        Layout.bottomMargin: 2
    }

    component ToolMenuButton: Rectangle {
        id: tmb
        property string text: ""
        property bool active: false
        signal clicked()

        implicitHeight: 28
        implicitWidth: tmbLbl.implicitWidth + 18
        radius: 6
        color: tmb.active
               ? (tmbMa.pressed ? win.t.accentPressed : (tmbMa.containsMouse ? win.t.accentHover : win.t.accent))
               : (tmbMa.pressed ? win.t.pressedBg : (tmbMa.containsMouse ? win.t.hoverBg : win.t.subtleBg))
        border.color: tmb.active ? win.t.accentPressed : win.t.border
        border.width: win.t.borderWidth

        Label {
            id: tmbLbl
            anchors.centerIn: parent
            text: tmb.text
            font.pixelSize: 11
            font.weight: Font.Medium
            color: tmb.active ? win.t.onAccent : win.t.textPrimary
        }

        MouseArea {
            id: tmbMa
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: tmb.clicked()
        }
    }

    component PopupFooter: Rectangle {
        id: pf
        property string errorText: ""
        signal cancelClicked()
        signal applyClicked()
        signal okClicked()

        Layout.fillWidth: true
        color: win.t.windowBg
        implicitHeight: pfCol.implicitHeight

        Rectangle {
            anchors.top: parent.top
            width: parent.width
            height: win.t.borderWidth
            color: win.t.divider
        }

        ColumnLayout {
            id: pfCol
            width: parent.width
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.leftMargin: 12
                Layout.rightMargin: 12
                Layout.topMargin: 8
                visible: pf.errorText !== ""
                color: win.t.dangerSoftBg
                border.color: win.t.dangerSoftBorder
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: pfErrLbl.implicitHeight + 10

                Label {
                    id: pfErrLbl
                    anchors.fill: parent
                    anchors.margins: 5
                    text: pf.errorText
                    color: win.t.dangerSoftText
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: 10
                spacing: 8

                Item { Layout.fillWidth: true }

                Button {
                    text: "Cancel"
                    implicitWidth: 78
                    implicitHeight: 30
                    focusPolicy: Qt.StrongFocus
                    onClicked: {
                        forceActiveFocus()
                        pf.cancelClicked()
                    }
                }
                Button {
                    text: "Apply"
                    implicitWidth: 78
                    implicitHeight: 30
                    focusPolicy: Qt.StrongFocus
                    onClicked: {
                        forceActiveFocus()
                        pf.applyClicked()
                    }
                }
                Button {
                    id: pfOkBtn
                    text: "OK"
                    implicitWidth: 78
                    implicitHeight: 30
                    focusPolicy: Qt.StrongFocus
                    contentItem: Text {
                        text: pfOkBtn.text
                        color: win.t.onAccent
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 6
                        color: pfOkBtn.down ? win.t.accentPressed : (pfOkBtn.hovered ? win.t.accentHover : win.t.accent)
                        border.color: win.t.accentPressed
                        border.width: win.t.borderWidth > 1 ? 2 : 0
                    }
                    onClicked: {
                        forceActiveFocus()
                        pf.okClicked()
                    }
                }
            }
        }
    }

    FileDialog {
        id: inputDialog
        title: "Select Structure File"
        nameFilters: ["Structure files (*.cif *.extxyz *.xyz)", "All files (*)"]
        onAccepted: structureWin.dInputFile = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: outputDialog
        title: "Choose Output Path"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Images / Video (*.png *.svg *.mp4 *.gif *.webm)", "All files (*)"]
        onAccepted: structureWin.dOutputFile = ctrl.urlToPath(selectedFile.toString())
    }

    FileDialog {
        id: svgDialog
        title: "Choose SVG Output Path"
        fileMode: FileDialog.SaveFile
        nameFilters: ["SVG files (*.svg)", "All files (*)"]
        onAccepted: structureWin.dSvgOut = ctrl.urlToPath(selectedFile.toString())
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

    // ============================================================
    // FLOATING TOOL WINDOWS (staged drafts with Cancel / Apply / OK)
    // ============================================================

    Window {
        id: structureWin
        objectName: "structureWin"
        transientParent: win
        title: "Structure — render_atoms"
        width: 450
        height: 580
        minimumWidth: 380
        minimumHeight: 420
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dInputFile: ""
        property string dOutputFile: ""
        property string dSvgOut: ""
        property bool dSvgOnly: false
        property bool dSaveBlend: true
        property string dBlendOut: ""
        property bool dUnitCell: true
        property string dBoundary: "vesta"
        property double dBondScale: 1.2
        property int dRepeatX: 1
        property int dRepeatY: 1
        property int dRepeatZ: 1
        property string dFrameSpec: ""
        property double dFps: 24.0
        property bool dSaveFrames: false

        function currentDraftMap() {
            return {
                inputFile: dInputFile,
                outputFile: dOutputFile,
                svgOut: dSvgOut,
                svgOnly: dSvgOnly,
                saveBlend: dSaveBlend,
                blendOut: dBlendOut,
                unitCell: dUnitCell,
                boundary: dBoundary,
                bondScale: dBondScale,
                repeatX: dRepeatX,
                repeatY: dRepeatY,
                repeatZ: dRepeatZ,
                frameSpec: dFrameSpec,
                fps: dFps,
                saveFrames: dSaveFrames
            }
        }

        function openPanel() {
            dInputFile = ctrl.inputFile
            dOutputFile = ctrl.outputFile
            dSvgOut = ctrl.svgOut
            dSvgOnly = ctrl.svgOnly
            dSaveBlend = ctrl.saveBlend
            dBlendOut = ctrl.blendOut
            dUnitCell = ctrl.unitCell
            dBoundary = ctrl.boundary
            dBondScale = ctrl.bondScale
            dRepeatX = ctrl.repeatX
            dRepeatY = ctrl.repeatY
            dRepeatZ = ctrl.repeatZ
            dFrameSpec = ctrl.frameSpec
            dFps = ctrl.fps
            dSaveFrames = ctrl.saveFrames
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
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
                            text: structureWin.dInputFile
                            placeholderText: "MOF-5.cif"
                            onTextEdited: structureWin.dInputFile = text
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
                            text: structureWin.dOutputFile
                            placeholderText: "Auto (<stem>_render.png / .mp4)"
                            onTextEdited: structureWin.dOutputFile = text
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
                            text: structureWin.dSvgOut
                            placeholderText: "Optional Line Art SVG path"
                            onTextEdited: structureWin.dSvgOut = text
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
                            checked: structureWin.dSvgOnly
                            onToggled: structureWin.dSvgOnly = checked
                        }
                        CheckBox {
                            text: "Save .blend"
                            checked: structureWin.dSaveBlend
                            onToggled: structureWin.dSaveBlend = checked
                        }
                        CheckBox {
                            text: "Unit cell"
                            checked: structureWin.dUnitCell
                            onToggled: structureWin.dUnitCell = checked
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        visible: structureWin.dSaveBlend
                        FormLabel { text: "Blend path" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dBlendOut
                            placeholderText: "Auto (<stem>.blend)"
                            onTextEdited: structureWin.dBlendOut = text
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
                            currentIndex: Math.max(0, ctrl.boundaryModes.indexOf(structureWin.dBoundary))
                            onActivated: function(idx) { structureWin.dBoundary = ctrl.boundaryModes[idx] }
                            Binding { target: boundaryCombo; property: "currentIndex"; value: Math.max(0, ctrl.boundaryModes.indexOf(structureWin.dBoundary)) }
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
                            value: structureWin.dBondScale
                            onMoved: structureWin.dBondScale = Math.round(value * 100) / 100
                            Binding { target: bondScaleSlider; property: "value"; value: structureWin.dBondScale; when: !bondScaleSlider.pressed }
                        }
                        Label {
                            text: structureWin.dBondScale.toFixed(2)
                            Layout.preferredWidth: 38
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Repeat (a,b,c)" }
                        SpinBox {
                            from: 1; to: 10
                            value: structureWin.dRepeatX
                            Layout.fillWidth: true
                            onValueModified: structureWin.dRepeatX = value
                        }
                        SpinBox {
                            from: 1; to: 10
                            value: structureWin.dRepeatY
                            Layout.fillWidth: true
                            onValueModified: structureWin.dRepeatY = value
                        }
                        SpinBox {
                            from: 1; to: 10
                            value: structureWin.dRepeatZ
                            Layout.fillWidth: true
                            onValueModified: structureWin.dRepeatZ = value
                        }
                    }

                    SectionHeading { text: "Trajectory / Frames" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Frame slice" }
                        TextField {
                            Layout.fillWidth: true
                            text: structureWin.dFrameSpec
                            placeholderText: "All (or e.g. 0, 0:20:2)"
                            onTextEdited: structureWin.dFrameSpec = text
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "FPS" }
                        SpinBox {
                            from: 1; to: 120
                            value: Math.round(structureWin.dFps)
                            Layout.preferredWidth: 96
                            onValueModified: structureWin.dFps = value
                        }
                        Item { Layout.fillWidth: true }
                        CheckBox {
                            text: "Save independent frames"
                            checked: structureWin.dSaveFrames
                            onToggled: structureWin.dSaveFrames = checked
                        }
                    }
                }
            }

            PopupFooter {
                errorText: structureWin.panelError
                onCancelClicked: structureWin.cancelAndClose()
                onApplyClicked: structureWin.applyDraft()
                onOkClicked: structureWin.okAndClose()
            }
        }
    }

    Window {
        id: styleWin
        objectName: "styleWin"
        transientParent: win
        title: "Style — render_atoms"
        width: 450
        height: 540
        minimumWidth: 380
        minimumHeight: 400
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dRepresentation: "ball+stick"
        property string dColorScheme: "studio"
        property string dMaterial: "shiny"
        property string dBgColor: "studio"
        property string dAtomColors: ""
        property bool dReflectMaterials: true
        property string dUiTheme: "light"

        function currentDraftMap() {
            return {
                representation: dRepresentation,
                colorScheme: dColorScheme,
                material: dMaterial,
                bgColor: dBgColor,
                atomColors: dAtomColors,
                reflectMaterials: dReflectMaterials,
                uiTheme: dUiTheme
            }
        }

        function openPanel() {
            dRepresentation = ctrl.representation
            dColorScheme = ctrl.colorScheme
            dMaterial = ctrl.material
            dBgColor = ctrl.bgColor
            dAtomColors = ctrl.atomColors
            dReflectMaterials = ctrl.reflectMaterials
            dUiTheme = ctrl.uiTheme
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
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
                            currentIndex: Math.max(0, ctrl.representationStyles.indexOf(styleWin.dRepresentation))
                            onActivated: function(idx) { styleWin.dRepresentation = ctrl.representationStyles[idx] }
                            Binding { target: representationCombo; property: "currentIndex"; value: Math.max(0, ctrl.representationStyles.indexOf(styleWin.dRepresentation)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Color scheme" }
                        ComboBox {
                            id: colorSchemeCombo
                            Layout.fillWidth: true
                            model: ctrl.colorSchemes
                            currentIndex: Math.max(0, ctrl.colorSchemes.indexOf(styleWin.dColorScheme))
                            onActivated: function(idx) { styleWin.dColorScheme = ctrl.colorSchemes[idx] }
                            Binding { target: colorSchemeCombo; property: "currentIndex"; value: Math.max(0, ctrl.colorSchemes.indexOf(styleWin.dColorScheme)) }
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
                            currentIndex: Math.max(0, ctrl.materialPresets.indexOf(styleWin.dMaterial))
                            onActivated: function(idx) { styleWin.dMaterial = ctrl.materialPresets[idx] }
                            Binding { target: materialCombo; property: "currentIndex"; value: Math.max(0, ctrl.materialPresets.indexOf(styleWin.dMaterial)) }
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
                            border.color: win.t.border
                            border.width: win.t.borderWidth
                            color: win.resolveSwatchColor(styleWin.dBgColor)
                        }
                        TextField {
                            Layout.fillWidth: true
                            text: styleWin.dBgColor
                            placeholderText: "white, #1e293b, studio, transparent"
                            onTextEdited: styleWin.dBgColor = text
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Item { Layout.preferredWidth: 102 }
                        Button {
                            text: "White"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "white"
                        }
                        Button {
                            text: "Black"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "black"
                        }
                        Button {
                            text: "Studio"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "studio"
                        }
                        Button {
                            text: "Alpha"
                            Layout.fillWidth: true
                            onClicked: styleWin.dBgColor = "transparent"
                        }
                    }

                    SectionHeading { text: "Per-Element Overrides" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Atom colors" }
                        TextField {
                            Layout.fillWidth: true
                            text: styleWin.dAtomColors
                            placeholderText: "e.g. Zn=#2563eb, O=#dc2626"
                            onTextEdited: styleWin.dAtomColors = text
                        }
                    }

                    Label {
                        text: "Comma-separated EL=COLOR entries using named colors, #RRGGBB, or r,g,b."
                        font.pixelSize: 11
                        color: win.t.textMuted
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                        Layout.leftMargin: 108
                    }

                    SectionHeading { text: "Live Preview" }

                    CheckBox {
                        text: "Reflect materials in VTK preview (PBR + studio IBL)"
                        checked: styleWin.dReflectMaterials
                        onToggled: styleWin.dReflectMaterials = checked
                    }

                    SectionHeading { text: "GUI Appearance" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "GUI theme" }
                        ComboBox {
                            id: styleUiThemeCombo
                            objectName: "styleUiThemeCombo"
                            Layout.fillWidth: true
                            model: ctrl.uiThemeLabels
                            currentIndex: Math.max(0, ctrl.uiThemeNames.indexOf(styleWin.dUiTheme))
                            onActivated: function(idx) { styleWin.dUiTheme = ctrl.uiThemeNames[idx] }
                            Binding {
                                target: styleUiThemeCombo
                                property: "currentIndex"
                                value: Math.max(0, ctrl.uiThemeNames.indexOf(styleWin.dUiTheme))
                            }
                        }
                    }
                }
            }

            PopupFooter {
                errorText: styleWin.panelError
                onCancelClicked: styleWin.cancelAndClose()
                onApplyClicked: styleWin.applyDraft()
                onOkClicked: styleWin.okAndClose()
            }
        }
    }

    Window {
        id: cameraWin
        objectName: "cameraWin"
        transientParent: win
        title: "Camera — render_atoms"
        width: 450
        height: 550
        minimumWidth: 380
        minimumHeight: 420
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dProjection: "perspective"
        property double dZoom: 1.0
        property double dRx: 18.0
        property double dRy: -28.0
        property double dRz: 0.0
        property double dViewDirX: 0.0
        property double dViewDirY: 0.0
        property double dViewDirZ: 1.0
        property int dWidth: 1920
        property int dHeight: 1080
        property int dSamples: 96

        function currentDraftMap() {
            return {
                projection: dProjection,
                zoom: dZoom,
                rx: dRx,
                ry: dRy,
                rz: dRz,
                viewDirX: dViewDirX,
                viewDirY: dViewDirY,
                viewDirZ: dViewDirZ,
                width: dWidth,
                height: dHeight,
                samples: dSamples
            }
        }

        function openPanel() {
            dProjection = ctrl.projection
            dZoom = ctrl.zoom
            dRx = ctrl.rx
            dRy = ctrl.ry
            dRz = ctrl.rz
            dViewDirX = ctrl.viewDirX
            dViewDirY = ctrl.viewDirY
            dViewDirZ = ctrl.viewDirZ
            dWidth = ctrl.width
            dHeight = ctrl.height
            dSamples = ctrl.samples
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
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
                            currentIndex: Math.max(0, ctrl.projectionModes.indexOf(cameraWin.dProjection))
                            onActivated: function(idx) { cameraWin.dProjection = ctrl.projectionModes[idx] }
                            Binding { target: projectionCombo; property: "currentIndex"; value: Math.max(0, ctrl.projectionModes.indexOf(cameraWin.dProjection)) }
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
                            value: cameraWin.dZoom
                            onMoved: cameraWin.dZoom = Math.round(value * 100) / 100
                            Binding { target: zoomSlider; property: "value"; value: cameraWin.dZoom; when: !zoomSlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dZoom.toFixed(2)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v) && v > 0) cameraWin.dZoom = Math.max(0.25, Math.min(10.0, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v) && v > 0) cameraWin.dZoom = Math.max(0.25, Math.min(10.0, v))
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
                            value: cameraWin.dRx
                            onMoved: cameraWin.dRx = Math.round(value * 10) / 10
                            Binding { target: rxSlider; property: "value"; value: cameraWin.dRx; when: !rxSlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dRx.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRx = Math.max(-180, Math.min(180, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRx = Math.max(-180, Math.min(180, v))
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
                            value: cameraWin.dRy
                            onMoved: cameraWin.dRy = Math.round(value * 10) / 10
                            Binding { target: rySlider; property: "value"; value: cameraWin.dRy; when: !rySlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dRy.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRy = Math.max(-180, Math.min(180, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRy = Math.max(-180, Math.min(180, v))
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
                            value: cameraWin.dRz
                            onMoved: cameraWin.dRz = Math.round(value * 10) / 10
                            Binding { target: rzSlider; property: "value"; value: cameraWin.dRz; when: !rzSlider.pressed }
                        }
                        TextField {
                            Layout.preferredWidth: 56
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 11
                            text: cameraWin.dRz.toFixed(1)
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRz = Math.max(-180, Math.min(180, v))
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dRz = Math.max(-180, Math.min(180, v))
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Button {
                            text: "VESTA"
                            Layout.fillWidth: true
                            onClicked: {
                                cameraWin.dRx = 0; cameraWin.dRy = 0; cameraWin.dRz = 0
                                cameraWin.dViewDirX = 0; cameraWin.dViewDirY = 0; cameraWin.dViewDirZ = 1
                            }
                        }
                        Button {
                            text: "3/4"
                            Layout.fillWidth: true
                            onClicked: {
                                cameraWin.dRx = 22; cameraWin.dRy = -32; cameraWin.dRz = 0
                                cameraWin.dViewDirX = 0; cameraWin.dViewDirY = 0; cameraWin.dViewDirZ = 1
                            }
                        }
                        Button {
                            text: "a-axis"
                            Layout.fillWidth: true
                            onClicked: {
                                cameraWin.dRx = 0; cameraWin.dRy = -90; cameraWin.dRz = 0
                                cameraWin.dViewDirX = 0; cameraWin.dViewDirY = 0; cameraWin.dViewDirZ = 1
                            }
                        }
                        Button {
                            text: "b-axis"
                            Layout.fillWidth: true
                            onClicked: {
                                cameraWin.dRx = 90; cameraWin.dRy = 0; cameraWin.dRz = 0
                                cameraWin.dViewDirX = 0; cameraWin.dViewDirY = 0; cameraWin.dViewDirZ = 1
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "View dir" }
                        TextField {
                            Layout.fillWidth: true
                            text: cameraWin.dViewDirX.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirX = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirX = v
                            }
                        }
                        TextField {
                            Layout.fillWidth: true
                            text: cameraWin.dViewDirY.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirY = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirY = v
                            }
                        }
                        TextField {
                            Layout.fillWidth: true
                            text: cameraWin.dViewDirZ.toString()
                            onTextEdited: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirZ = v
                            }
                            onEditingFinished: {
                                var v = parseFloat(text)
                                if (isFinite(v)) cameraWin.dViewDirZ = v
                            }
                        }
                    }

                    SectionHeading { text: "Resolution & Sampling" }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Width × Height" }
                        SpinBox {
                            from: 64; to: 7680; stepSize: 64; editable: true
                            value: cameraWin.dWidth
                            Layout.fillWidth: true
                            onValueModified: cameraWin.dWidth = value
                        }
                        Label { text: "×"; color: win.t.textMuted }
                        SpinBox {
                            from: 64; to: 7680; stepSize: 64; editable: true
                            value: cameraWin.dHeight
                            Layout.fillWidth: true
                            onValueModified: cameraWin.dHeight = value
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Item { Layout.preferredWidth: 102 }
                        Button {
                            text: "1080p"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 1920; cameraWin.dHeight = 1080 }
                        }
                        Button {
                            text: "1440²"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 1440; cameraWin.dHeight = 1440 }
                        }
                        Button {
                            text: "2400²"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 2400; cameraWin.dHeight = 2400 }
                        }
                        Button {
                            text: "4K"
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            onClicked: { cameraWin.dWidth = 3840; cameraWin.dHeight = 2160 }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        FormLabel { text: "Samples" }
                        SpinBox {
                            from: 1; to: 2048; stepSize: 8; editable: true
                            value: cameraWin.dSamples
                            Layout.preferredWidth: 108
                            onValueModified: cameraWin.dSamples = value
                        }
                        Button {
                            text: "32"
                            font.pixelSize: 10
                            implicitWidth: 38
                            onClicked: cameraWin.dSamples = 32
                        }
                        Button {
                            text: "64"
                            font.pixelSize: 10
                            implicitWidth: 38
                            onClicked: cameraWin.dSamples = 64
                        }
                        Button {
                            text: "128"
                            font.pixelSize: 10
                            implicitWidth: 42
                            onClicked: cameraWin.dSamples = 128
                        }
                        Button {
                            text: "256"
                            font.pixelSize: 10
                            implicitWidth: 42
                            onClicked: cameraWin.dSamples = 256
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }

            PopupFooter {
                errorText: cameraWin.panelError
                onCancelClicked: cameraWin.cancelAndClose()
                onApplyClicked: cameraWin.applyDraft()
                onOkClicked: cameraWin.okAndClose()
            }
        }
    }

    Window {
        id: lightsWin
        objectName: "lightsWin"
        transientParent: win
        title: "Lights — render_atoms"
        width: 480
        height: 620
        minimumWidth: 420
        minimumHeight: 460
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        property var origSnapshot: ({})
        property bool appliedInSession: false
        property string panelError: ""

        property string dLightPreset: "screen"
        property double dLightEnergy: 1.05
        property double dLightAzimuth: 0.0
        property double dLightElevation: 0.0
        property double dLightSize: 1.0
        property double dExposure: -0.15
        property string dEnvStrength: ""
        property bool dShadows: true
        property bool dReflectLights: true
        property bool dShowLights: false
        property string dKeyEnergy: ""
        property string dFillEnergy: ""
        property string dRimEnergy: ""
        property string dTopEnergy: ""
        property string dKeyColor: ""
        property string dFillColor: ""
        property string dRimColor: ""
        property string dTopColor: ""
        property string dKeyPos: ""
        property string dFillPos: ""
        property string dRimPos: ""
        property string dTopPos: ""

        function currentDraftMap() {
            return {
                lightPreset: dLightPreset,
                lightEnergy: dLightEnergy,
                lightAzimuth: dLightAzimuth,
                lightElevation: dLightElevation,
                lightSize: dLightSize,
                exposure: dExposure,
                envStrength: dEnvStrength,
                shadows: dShadows,
                reflectLights: dReflectLights,
                showLights: dShowLights,
                keyEnergy: dKeyEnergy,
                fillEnergy: dFillEnergy,
                rimEnergy: dRimEnergy,
                topEnergy: dTopEnergy,
                keyColor: dKeyColor,
                fillColor: dFillColor,
                rimColor: dRimColor,
                topColor: dTopColor,
                keyPos: dKeyPos,
                fillPos: dFillPos,
                rimPos: dRimPos,
                topPos: dTopPos
            }
        }

        function openPanel() {
            dLightPreset = ctrl.lightPreset
            dLightEnergy = ctrl.lightEnergy
            dLightAzimuth = ctrl.lightAzimuth
            dLightElevation = ctrl.lightElevation
            dLightSize = ctrl.lightSize
            dExposure = ctrl.exposure
            dEnvStrength = ctrl.envStrength
            dShadows = ctrl.shadows
            dReflectLights = ctrl.reflectLights
            dShowLights = ctrl.showLights
            dKeyEnergy = ctrl.keyEnergy
            dFillEnergy = ctrl.fillEnergy
            dRimEnergy = ctrl.rimEnergy
            dTopEnergy = ctrl.topEnergy
            dKeyColor = ctrl.keyColor
            dFillColor = ctrl.fillColor
            dRimColor = ctrl.rimColor
            dTopColor = ctrl.topColor
            dKeyPos = ctrl.keyPos
            dFillPos = ctrl.fillPos
            dRimPos = ctrl.rimPos
            dTopPos = ctrl.topPos
            origSnapshot = currentDraftMap()
            appliedInSession = false
            panelError = ""
            show()
            raise()
            requestActivate()
        }

        function applyDraft() {
            if (ctrl.applyPanel(currentDraftMap())) {
                appliedInSession = true
                panelError = ""
                return true
            }
            panelError = ctrl.errorText
            return false
        }

        function okAndClose() {
            if (applyDraft()) {
                appliedInSession = false
                visible = false
            }
        }

        function cancelAndClose() {
            if (appliedInSession) {
                ctrl.applyPanel(origSnapshot)
            }
            appliedInSession = false
            panelError = ""
            visible = false
        }

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            cancelAndClose()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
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
                            currentIndex: Math.max(0, ctrl.lightPresets.indexOf(lightsWin.dLightPreset))
                            onActivated: function(idx) { lightsWin.dLightPreset = ctrl.lightPresets[idx] }
                            Binding { target: lightPresetCombo; property: "currentIndex"; value: Math.max(0, ctrl.lightPresets.indexOf(lightsWin.dLightPreset)) }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Item { Layout.preferredWidth: 102 }
                        Button {
                            text: "Screen"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "screen"
                        }
                        Button {
                            text: "Publication"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "publication"
                        }
                        Button {
                            text: "Studio"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "studio"
                        }
                        Button {
                            text: "Dramatic"
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            onClicked: lightsWin.dLightPreset = "dramatic"
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Energy" }
                        Slider {
                            id: lightEnergySlider
                            Layout.fillWidth: true
                            from: 0.0; to: 3.0; stepSize: 0.05
                            value: lightsWin.dLightEnergy
                            onMoved: lightsWin.dLightEnergy = Math.round(value * 100) / 100
                            Binding { target: lightEnergySlider; property: "value"; value: lightsWin.dLightEnergy; when: !lightEnergySlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightEnergy.toFixed(2) + "×"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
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
                            value: lightsWin.dLightAzimuth
                            onMoved: lightsWin.dLightAzimuth = Math.round(value * 10) / 10
                            Binding { target: lightAzSlider; property: "value"; value: lightsWin.dLightAzimuth; when: !lightAzSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightAzimuth.toFixed(0) + "°"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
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
                            value: lightsWin.dLightElevation
                            onMoved: lightsWin.dLightElevation = Math.round(value * 10) / 10
                            Binding { target: lightElSlider; property: "value"; value: lightsWin.dLightElevation; when: !lightElSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightElevation.toFixed(0) + "°"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Softbox size" }
                        Slider {
                            id: lightSizeSlider
                            Layout.fillWidth: true
                            from: 0.2; to: 3.0; stepSize: 0.1
                            value: lightsWin.dLightSize
                            onMoved: lightsWin.dLightSize = Math.round(value * 100) / 100
                            Binding { target: lightSizeSlider; property: "value"; value: lightsWin.dLightSize; when: !lightSizeSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dLightSize.toFixed(1) + "×"
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Exposure (EV)" }
                        Slider {
                            id: exposureSlider
                            Layout.fillWidth: true
                            from: -2.0; to: 2.0; stepSize: 0.05
                            value: lightsWin.dExposure
                            onMoved: lightsWin.dExposure = Math.round(value * 100) / 100
                            Binding { target: exposureSlider; property: "value"; value: lightsWin.dExposure; when: !exposureSlider.pressed }
                        }
                        Label {
                            text: lightsWin.dExposure.toFixed(2)
                            Layout.preferredWidth: 46
                            horizontalAlignment: Text.AlignRight
                            font.family: "monospace"
                            font.pixelSize: 12
                            color: win.t.textPrimary
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        FormLabel { text: "Env strength" }
                        TextField {
                            Layout.preferredWidth: 92
                            text: lightsWin.dEnvStrength
                            placeholderText: "preset"
                            onTextEdited: lightsWin.dEnvStrength = text
                        }
                        Item { Layout.fillWidth: true }
                        CheckBox {
                            text: "Cast shadows"
                            checked: lightsWin.dShadows
                            onToggled: lightsWin.dShadows = checked
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        CheckBox {
                            text: "Reflect lights in VTK"
                            font.pixelSize: 11
                            checked: lightsWin.dReflectLights
                            onToggled: lightsWin.dReflectLights = checked
                        }
                        CheckBox {
                            text: "Show light positions"
                            font.pixelSize: 11
                            checked: lightsWin.dShowLights
                            onToggled: lightsWin.dShowLights = checked
                        }
                    }

                    SectionHeading { text: "Per-Light Overrides (optional)" }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 4
                        columnSpacing: 5
                        rowSpacing: 6

                        Label { text: "Slot"; font.pixelSize: 11; color: win.t.textMuted; Layout.preferredWidth: 32 }
                        Label { text: "Energy"; font.pixelSize: 11; color: win.t.textMuted; Layout.preferredWidth: 68 }
                        Label { text: "Color"; font.pixelSize: 11; color: win.t.textMuted; Layout.fillWidth: true }
                        Label { text: "Pos (x,y,z)"; font.pixelSize: 11; color: win.t.textMuted; Layout.preferredWidth: 116 }

                        Label { text: "Key"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dKeyEnergy; placeholderText: "def"; onTextEdited: lightsWin.dKeyEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dKeyColor; placeholderText: "#ffe0b2"; onTextEdited: lightsWin.dKeyColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dKeyPos; placeholderText: "2, 1.8, 2.2"; onTextEdited: lightsWin.dKeyPos = text }

                        Label { text: "Fill"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dFillEnergy; placeholderText: "def"; onTextEdited: lightsWin.dFillEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dFillColor; placeholderText: "#80bfff"; onTextEdited: lightsWin.dFillColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dFillPos; placeholderText: "-2.2, -0.4, 1.6"; onTextEdited: lightsWin.dFillPos = text }

                        Label { text: "Rim"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dRimEnergy; placeholderText: "def"; onTextEdited: lightsWin.dRimEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dRimColor; placeholderText: "#ffffff"; onTextEdited: lightsWin.dRimColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dRimPos; placeholderText: "-1.4, 2, -2.2"; onTextEdited: lightsWin.dRimPos = text }

                        Label { text: "Top"; font.pixelSize: 12; color: win.t.textSecondary }
                        TextField { Layout.preferredWidth: 68; font.pixelSize: 11; text: lightsWin.dTopEnergy; placeholderText: "def"; onTextEdited: lightsWin.dTopEnergy = text }
                        TextField { Layout.fillWidth: true; font.pixelSize: 11; text: lightsWin.dTopColor; placeholderText: "#f0f7ff"; onTextEdited: lightsWin.dTopColor = text }
                        TextField { Layout.preferredWidth: 116; font.pixelSize: 11; text: lightsWin.dTopPos; placeholderText: "0, 2.8, 0.6"; onTextEdited: lightsWin.dTopPos = text }
                    }
                }
            }

            PopupFooter {
                errorText: lightsWin.panelError
                onCancelClicked: lightsWin.cancelAndClose()
                onApplyClicked: lightsWin.applyDraft()
                onOkClicked: lightsWin.okAndClose()
            }
        }
    }

    Window {
        id: logWin
        objectName: "logWin"
        transientParent: win
        title: "Render Log — render_atoms"
        width: 640
        height: 340
        minimumWidth: 420
        minimumHeight: 220
        visible: false
        color: win.t.surfaceBg

        palette.window: win.t.surfaceBg
        palette.windowText: win.t.textPrimary
        palette.base: win.t.inputBg
        palette.alternateBase: win.t.subtleBg
        palette.text: win.t.textPrimary
        palette.button: win.t.subtleBg
        palette.buttonText: win.t.textPrimary
        palette.highlight: win.t.accent
        palette.highlightedText: win.t.onAccent
        palette.placeholderText: win.t.placeholderText
        palette.mid: win.t.border
        palette.dark: win.t.divider

        onClosing: function(close) {
            if (win.quitting) {
                close.accepted = true
                return
            }
            close.accepted = false
            visible = false
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                Layout.leftMargin: 12
                Layout.rightMargin: 8

                Label {
                    text: "Log"
                    font.pixelSize: 12
                    font.weight: Font.DemiBold
                    color: win.t.textSecondary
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
                height: win.t.borderWidth
                color: win.t.divider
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
                    color: win.t.textPrimary
                    background: Rectangle { color: win.t.windowBg }
                    text: ctrl.logText
                    onTextChanged: cursorPosition = length
                }
            }

            Rectangle {
                Layout.fillWidth: true
                height: win.t.borderWidth
                color: win.t.divider
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: 8

                Item { Layout.fillWidth: true }
                Button {
                    text: "Close"
                    implicitWidth: 78
                    implicitHeight: 28
                    onClicked: logWin.visible = false
                }
            }
        }
    }

    // ============================================================
    // MAIN WINDOW: Toolbar + full-bleed preview + bottom CLI bar
    // ============================================================
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Compact top toolbar
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 44
            color: win.t.surfaceBg

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 6

                ToolMenuButton {
                    text: "Structure"
                    active: structureWin.visible
                    onClicked: win.toggleToolWindow(structureWin)
                }
                ToolMenuButton {
                    text: "Style"
                    active: styleWin.visible
                    onClicked: win.toggleToolWindow(styleWin)
                }
                ToolMenuButton {
                    text: "Camera"
                    active: cameraWin.visible
                    onClicked: win.toggleToolWindow(cameraWin)
                }
                ToolMenuButton {
                    text: "Lights"
                    active: lightsWin.visible
                    onClicked: win.toggleToolWindow(lightsWin)
                }

                ComboBox {
                    id: scenePresetCombo
                    objectName: "scenePresetCombo"
                    Layout.preferredWidth: 158
                    implicitHeight: 28
                    font.pixelSize: 11
                    model: ctrl.scenePresets
                    currentIndex: Math.max(0, ctrl.scenePresets.indexOf(ctrl.activePreset))
                    displayText: ctrl.activePreset !== "" ? ("Scene: " + ctrl.activePreset) : "Scene: custom"
                    onActivated: function(idx) { ctrl.applyScenePreset(ctrl.scenePresets[idx]) }
                    Binding {
                        target: scenePresetCombo
                        property: "currentIndex"
                        value: ctrl.scenePresets.indexOf(ctrl.activePreset)
                        when: ctrl.activePreset !== ""
                    }
                }

                Rectangle {
                    Layout.preferredWidth: win.t.borderWidth
                    Layout.preferredHeight: 22
                    color: win.t.divider
                }

                // Compact Live (VTK) | Blender toggle
                Rectangle {
                    color: win.t.subtleBg
                    radius: 6
                    border.color: win.t.border
                    border.width: win.t.borderWidth
                    implicitHeight: 28
                    implicitWidth: toggleRow.implicitWidth + 4

                    RowLayout {
                        id: toggleRow
                        anchors.centerIn: parent
                        spacing: 2

                        Rectangle {
                            implicitHeight: 22
                            implicitWidth: liveLbl.implicitWidth + 14
                            radius: 4
                            opacity: ctrl.vtkAvailable ? 1.0 : 0.45
                            color: ctrl.previewMode === "live" ? win.t.accent : "transparent"

                            Label {
                                id: liveLbl
                                anchors.centerIn: parent
                                text: "Live (VTK)"
                                font.pixelSize: 11
                                font.weight: Font.Medium
                                color: ctrl.previewMode === "live" ? win.t.onAccent : win.t.textSecondary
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
                            implicitWidth: blenderLbl.implicitWidth + 14
                            radius: 4
                            color: ctrl.previewMode === "blender" ? win.t.accent : "transparent"

                            Label {
                                id: blenderLbl
                                anchors.centerIn: parent
                                text: "Blender"
                                font.pixelSize: 11
                                font.weight: Font.Medium
                                color: ctrl.previewMode === "blender" ? win.t.onAccent : win.t.textSecondary
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: ctrl.previewMode = "blender"
                            }
                        }
                    }
                }

                // Quick VTK preview overlay pills (Mat | Lights | Light Pos)
                RowLayout {
                    spacing: 4
                    visible: ctrl.previewMode === "live" && ctrl.vtkAvailable

                    Rectangle {
                        implicitHeight: 24
                        implicitWidth: matPillLbl.implicitWidth + 12
                        radius: 4
                        color: ctrl.reflectMaterials ? win.t.accentSoftBg : win.t.subtleBg
                        border.color: ctrl.reflectMaterials ? win.t.accentSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: matPillLbl
                            anchors.centerIn: parent
                            text: "Mat"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.reflectMaterials ? win.t.accentSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.reflectMaterials = !ctrl.reflectMaterials
                        }
                    }

                    Rectangle {
                        implicitHeight: 24
                        implicitWidth: ltPillLbl.implicitWidth + 12
                        radius: 4
                        color: ctrl.reflectLights ? win.t.accentSoftBg : win.t.subtleBg
                        border.color: ctrl.reflectLights ? win.t.accentSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: ltPillLbl
                            anchors.centerIn: parent
                            text: "Lights"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.reflectLights ? win.t.accentSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.reflectLights = !ctrl.reflectLights
                        }
                    }

                    Rectangle {
                        implicitHeight: 24
                        implicitWidth: posPillLbl.implicitWidth + 12
                        radius: 4
                        color: ctrl.showLights ? win.t.warnSoftBg : win.t.subtleBg
                        border.color: ctrl.showLights ? win.t.warnSoftBorder : win.t.border
                        border.width: win.t.borderWidth
                        Label {
                            id: posPillLbl
                            anchors.centerIn: parent
                            text: "Light Pos"
                            font.pixelSize: 10
                            font.weight: Font.Medium
                            color: ctrl.showLights ? win.t.warnSoftText : win.t.textMuted
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.showLights = !ctrl.showLights
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                Button {
                    text: "Load"
                    implicitHeight: 28
                    font.pixelSize: 11
                    onClicked: loadCfgDialog.open()
                }
                Button {
                    text: "Save"
                    implicitHeight: 28
                    font.pixelSize: 11
                    onClicked: saveCfgDialog.open()
                }
                Button {
                    text: "Reset"
                    implicitHeight: 28
                    font.pixelSize: 11
                    onClicked: ctrl.resetDefaults()
                }
                Button {
                    id: renderBtn
                    text: ctrl.isRendering ? "Cancel" : "Render"
                    Layout.preferredWidth: 92
                    Layout.preferredHeight: 30
                    contentItem: Text {
                        text: renderBtn.text
                        color: ctrl.isRendering ? win.t.onDanger : win.t.onAccent
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 6
                        color: ctrl.isRendering
                               ? (renderBtn.down ? win.t.dangerPressed : (renderBtn.hovered ? win.t.dangerHover : win.t.danger))
                               : (renderBtn.down ? win.t.accentPressed : (renderBtn.hovered ? win.t.accentHover : win.t.accent))
                        border.color: ctrl.isRendering ? win.t.dangerPressed : win.t.accentPressed
                        border.width: win.t.borderWidth > 1 ? 2 : 0
                    }
                    onClicked: ctrl.isRendering ? ctrl.cancelRender() : ctrl.startRender()
                }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: win.t.borderWidth
                color: win.t.divider
            }
        }

        // Slim conditional error banner (0px when empty)
        Rectangle {
            Layout.fillWidth: true
            visible: ctrl.errorText !== ""
            color: win.t.dangerSoftBg
            implicitHeight: visible ? Math.max(28, errLbl.implicitHeight + 8) : 0

            Label {
                id: errLbl
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                verticalAlignment: Text.AlignVCenter
                text: ctrl.errorText
                color: win.t.dangerSoftText
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: win.t.borderWidth
                color: win.t.dangerSoftBorder
            }
        }

        // Full-bleed Preview Viewport
        Item {
            id: viewportItem
            objectName: "viewportItem"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            Component.onCompleted: ctrl.setViewportSize(Math.round(width), Math.round(height))
            onWidthChanged: ctrl.setViewportSize(Math.round(width), Math.round(height))
            onHeightChanged: ctrl.setViewportSize(Math.round(width), Math.round(height))

            // Live VTK interactive preview
            Image {
                id: liveImg
                objectName: "liveImg"
                anchors.fill: parent
                source: ctrl.livePreviewSource
                fillMode: Image.PreserveAspectFit
                cache: false
                asynchronous: false
                smooth: true
                visible: ctrl.previewMode === "live" && ctrl.livePreviewSource !== ""
            }

            // Blender rendered preview
            Image {
                id: previewImg
                anchors.fill: parent
                anchors.margins: 4
                source: ctrl.previewSource
                fillMode: Image.PreserveAspectFit
                cache: false
                asynchronous: true
                visible: ctrl.previewMode === "blender" && ctrl.previewSource !== ""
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

            // Top-right floating summary pill
            Rectangle {
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 10
                color: win.t.pillBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: summaryPillLbl.implicitHeight + 8
                implicitWidth: summaryPillLbl.implicitWidth + 14

                Label {
                    id: summaryPillLbl
                    anchors.centerIn: parent
                    text: ctrl.representation + " · " + ctrl.projection + " · " + ctrl.colorScheme + " · " + ctrl.material + " · " + ctrl.lightPreset
                          + (ctrl.statusText !== "Ready" ? " · " + ctrl.statusText : "")
                    font.pixelSize: 10
                    color: ctrl.isRendering ? win.t.accentSoftText : win.t.textSecondary
                }
            }

            // Bottom-left floating info pill
            Rectangle {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                anchors.margins: 10
                visible: ctrl.previewMode === "live" && ctrl.liveInfoText !== ""
                color: win.t.pillBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: livePillLbl.implicitHeight + 8
                implicitWidth: livePillLbl.implicitWidth + 14

                Label {
                    id: livePillLbl
                    anchors.centerIn: parent
                    text: ctrl.liveInfoText + "  ·  Rot (" + ctrl.rx.toFixed(0) + "°, " + ctrl.ry.toFixed(0) + "°, " + ctrl.rz.toFixed(0) + "°)  ·  Drag: rotate · Shift: roll · Alt: lights · Scroll: zoom"
                    font.pixelSize: 10
                    color: win.t.textSecondary
                }
            }

            // Bottom-right compact zoom control pill
            Rectangle {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 10
                visible: ctrl.previewMode === "live" && ctrl.vtkAvailable
                color: win.t.pillStrongBg
                border.color: win.t.border
                border.width: win.t.borderWidth
                radius: 5
                implicitHeight: 24
                implicitWidth: zoomPillRow.implicitWidth + 6

                RowLayout {
                    id: zoomPillRow
                    anchors.centerIn: parent
                    spacing: 2

                    Rectangle {
                        implicitWidth: 22; implicitHeight: 20; radius: 3
                        color: zOutMa.pressed ? win.t.pressedBg : (zOutMa.containsMouse ? win.t.hoverBg : "transparent")
                        Label { anchors.centerIn: parent; text: "−"; font.pixelSize: 13; font.weight: Font.Bold; color: win.t.textPrimary }
                        MouseArea {
                            id: zOutMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.zoomBy(1.0 / 1.2)
                        }
                    }
                    Rectangle {
                        implicitWidth: zPctLbl.implicitWidth + 10; implicitHeight: 20; radius: 3
                        color: zRstMa.pressed ? win.t.pressedBg : (zRstMa.containsMouse ? win.t.hoverBg : "transparent")
                        Label {
                            id: zPctLbl; anchors.centerIn: parent
                            text: Math.round(ctrl.zoom * 100) + "%"
                            font.family: "monospace"; font.pixelSize: 10; color: win.t.textPrimary
                        }
                        MouseArea {
                            id: zRstMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.resetZoom()
                        }
                    }
                    Rectangle {
                        implicitWidth: 22; implicitHeight: 20; radius: 3
                        color: zInMa.pressed ? win.t.pressedBg : (zInMa.containsMouse ? win.t.hoverBg : "transparent")
                        Label { anchors.centerIn: parent; text: "+"; font.pixelSize: 13; font.weight: Font.Bold; color: win.t.textPrimary }
                        MouseArea {
                            id: zInMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: ctrl.zoomBy(1.2)
                        }
                    }
                }
            }

            // Empty-state placeholder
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
                    color: win.t.textSecondary
                    Layout.alignment: Qt.AlignHCenter
                }
                Label {
                    text: ctrl.previewMode === "live"
                          ? (ctrl.inputFile !== ""
                             ? "Preparing structure geometry and shaders in the background."
                             : "Open Structure to select a valid structure file for VTK preview.")
                          : "Adjust options in the toolbar windows and click Render."
                    font.pixelSize: 12
                    color: win.t.textMuted
                    Layout.alignment: Qt.AlignHCenter
                }
            }

            // Rendering overlay
            Rectangle {
                anchors.fill: parent
                color: win.t.busyBackdrop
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
                        color: win.t.textPrimary
                        Layout.alignment: Qt.AlignHCenter
                    }
                }
            }
        }

        // Multi-frame trajectory playback bar (only visible when >1 frame in Live VTK mode)
        Rectangle {
            Layout.fillWidth: true
            height: win.t.borderWidth
            color: win.t.divider
            visible: ctrl.previewMode === "live" && ctrl.frameCount > 1
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            color: win.t.surfaceBg
            visible: ctrl.previewMode === "live" && ctrl.frameCount > 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 6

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
                        color: ctrl.isPlaying ? win.t.onWarn : win.t.onAccent
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 5
                        color: ctrl.isPlaying
                               ? (playBtn.down ? win.t.warnPressed : (playBtn.hovered ? win.t.warnHover : win.t.warn))
                               : (playBtn.down ? win.t.accentPressed : (playBtn.hovered ? win.t.accentHover : win.t.accent))
                        border.color: ctrl.isPlaying ? win.t.warnPressed : win.t.accentPressed
                        border.width: win.t.borderWidth > 1 ? 2 : 0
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
                    color: win.t.textSecondary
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

        // Docked CLI command bar (with Theme selector, Copy, and Log popup button)
        Rectangle {
            objectName: "cliBar"
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            color: win.t.surfaceBg

            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: win.t.borderWidth
                color: win.t.divider
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 10
                spacing: 6

                Label {
                    text: "CLI"
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    color: win.t.textMuted
                }
                TextField {
                    Layout.fillWidth: true
                    text: ctrl.cliCommand
                    readOnly: true
                    selectByMouse: true
                    font.family: "monospace"
                    font.pixelSize: 11
                }
                ComboBox {
                    id: uiThemeCombo
                    objectName: "uiThemeCombo"
                    Layout.preferredWidth: 185
                    implicitHeight: 26
                    font.pixelSize: 11
                    model: ctrl.uiThemeLabels
                    currentIndex: Math.max(0, ctrl.uiThemeNames.indexOf(ctrl.uiTheme))
                    onActivated: function(idx) { ctrl.uiTheme = ctrl.uiThemeNames[idx] }
                    Binding {
                        target: uiThemeCombo
                        property: "currentIndex"
                        value: Math.max(0, ctrl.uiThemeNames.indexOf(ctrl.uiTheme))
                    }
                }
                Button {
                    text: "Copy"
                    implicitHeight: 26
                    font.pixelSize: 11
                    onClicked: ctrl.copyCliCommand()
                }
                Rectangle {
                    id: logBtn
                    objectName: "logBtn"
                    implicitHeight: 26
                    implicitWidth: logBtnRow.implicitWidth + 16
                    radius: 5
                    color: logWin.visible
                           ? (logBtnMa.pressed ? win.t.accentPressed : (logBtnMa.containsMouse ? win.t.accentHover : win.t.accent))
                           : (logBtnMa.pressed ? win.t.pressedBg : (logBtnMa.containsMouse ? win.t.hoverBg : win.t.subtleBg))
                    border.color: logWin.visible ? win.t.accentPressed : win.t.border
                    border.width: win.t.borderWidth

                    RowLayout {
                        id: logBtnRow
                        anchors.centerIn: parent
                        spacing: 5

                        Label {
                            text: "Log"
                            font.pixelSize: 11
                            font.weight: Font.Medium
                            color: logWin.visible ? win.t.onAccent : win.t.textPrimary
                        }
                        Rectangle {
                            visible: ctrl.errorText !== ""
                            width: 6
                            height: 6
                            radius: 3
                            color: logWin.visible ? win.t.onAccent : win.t.danger
                        }
                    }

                    MouseArea {
                        id: logBtnMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: win.toggleLogWindow()
                    }
                }
            }
        }
    }
}
